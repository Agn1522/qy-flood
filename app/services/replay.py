"""M5 回放：用输入快照重算，校验参数版本、输入指纹与结果一致性。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.audit import log_action
from app.services.forecast import get_run, initial_values
from app.services.util import jsonable
from core.adapter import (params_from_dict, run_ensemble, series_hash,
                          simulate_forecast)
from db.models import Alert, AuditLog


def _parse_snapshot(snap: Dict[str, Any]):
    rows = snap['series']
    times = [datetime.strptime(r['time'], '%Y-%m-%d %H:%M') for r in rows]
    p = np.array([r['p'] for r in rows], dtype=float)
    em = np.array([r['em'] for r in rows], dtype=float)
    q = np.array([np.nan if r['q_obs'] is None else r['q_obs'] for r in rows], dtype=float)
    digest = series_hash(list(p) + list(em) + [0.0 if not np.isfinite(v) else v for v in q])
    return rows, times, p, em, q, digest


def replay_run(db: Session, run_id: int, actor: str = 'operator',
               commit: bool = True) -> Dict[str, Any]:
    run = get_run(db, run_id)
    snap = dict(run.snapshot or {})
    if not snap.get('series'):
        raise ValueError(f'预报 {run_id} 缺少输入快照，无法回放')

    rows, times, p, em, q, digest = _parse_snapshot(snap)
    params = params_from_dict(snap['param_set']['params'])
    init = initial_values(type('_DS', (), {'initial_state': snap['dataset'].get('initial_state', {})})())  # type: ignore[arg-type]
    options = snap.get('options', {})
    correction_enabled = bool(options.get('correction_enabled', run.correction_enabled))
    window = int(options.get('correction_window', run.correction_window))

    if run.kind == 'ensemble':
        ens = run_ensemble(p, em, init, params, snap.get('scenarios', []),
                           times=times, q_obs=q, correction_enabled=correction_enabled,
                           correction_window=window)
        recomputed_peak = float(np.median(ens['peaks']))
        member_peaks = [round(float(m['output'].q_corr.max()), 3) for m in ens['members']]
    else:
        out = simulate_forecast(p, em, init, params, times=times, q_obs=q,
                                correction_enabled=correction_enabled,
                                correction_window=window)
        recomputed_peak = float(np.max(out.q_corr))
        member_peaks = None

    recorded_peak = float((run.metrics or {}).get('peak') or 0.0)
    hash_match = digest == run.input_hash and digest == snap.get('series_hash')
    peak_match = abs(recomputed_peak - recorded_peak) <= 0.01
    verified = bool(hash_match and peak_match)

    alert_ids = list(db.scalars(select(Alert.id).where(Alert.run_id == run.id)))
    logs = list(db.scalars(
        select(AuditLog).where(
            ((AuditLog.object_type == 'dataset')
             & (AuditLog.object_id == str(run.dataset_id)))
            | ((AuditLog.object_type == 'scheme')
               & (AuditLog.object_id == str(run.param_set_id)))
            | ((AuditLog.object_type == 'forecast')
               & (AuditLog.object_id == str(run.id)))
            | ((AuditLog.object_type == 'alert')
               & (AuditLog.object_id.in_([str(i) for i in alert_ids] or ['-1'])))
        ).order_by(AuditLog.id.asc())
    ))

    log_action(db, actor, 'forecast.replay', 'forecast', str(run.id),
               {'verified': verified, 'hash_match': hash_match,
                'peak_match': peak_match, 'recomputed_peak': round(recomputed_peak, 3)},
               commit=False)
    if commit:
        db.commit()

    return jsonable({
        'run': {
            'id': run.id, 'dataset_code': run.dataset_code, 'kind': run.kind,
            'mode': run.mode, 'scheme': f'{run.scheme_name} v{run.scheme_version}',
            'created_at': run.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'operator': run.operator, 'note': run.note,
        },
        'snapshot': snap,
        'verification': {
            'verified': verified,
            'series_hash': digest,
            'stored_hash': run.input_hash,
            'hash_match': hash_match,
            'recorded_peak': round(recorded_peak, 3),
            'recomputed_peak': round(recomputed_peak, 3),
            'peak_match': peak_match,
            'correction_enabled': correction_enabled,
            'correction_window': window,
            'member_peaks': member_peaks,
        },
        'steps': [
            {'step': s.step, 'time': s.time.strftime('%Y-%m-%d %H:%M'),
             'p': s.p, 'em': s.em, 'q_sim': s.q_sim, 'q_corr': s.q_corr,
             'q_obs': s.q_obs, 'q_lower': s.q_lower, 'q_upper': s.q_upper}
            for s in run.steps
        ],
        'audit_logs': [
            {'id': l.id, 'ts': l.ts.strftime('%Y-%m-%d %H:%M:%S'), 'actor': l.actor,
             'action': l.action, 'object_type': l.object_type,
             'object_id': l.object_id, 'detail': l.detail}
            for l in logs
        ],
    })
