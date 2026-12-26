"""M2 预报流水线（手动/定时）与 M5 输入快照。"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.alerts import create_alert
from app.services.audit import log_action
from app.services.loader import DatasetNotFound
from app.services.schemes import get_active, get_scheme
from app.services.util import jsonable
from core.adapter import (ForecastOutput, classify_level, compare_metrics,
                          evaluate_output, params_from_dict, series_hash,
                          simulate_forecast, water_level)
from core.xaj.data import AREA_KM2, DT_H, U_CONV
from db.models import Dataset, ForecastRun, ParamSet, RunStep, now_local

INITIAL_KEYS = ['WU0', 'WL0', 'WD0', 'S0', 'QS0', 'QI0', 'QG0']


def dataset_series(ds: Dataset):
    obs = list(ds.observations)
    if not obs:
        raise ValueError(f'数据集 {ds.code} 没有观测记录')
    times = [o.time for o in obs]
    p = np.array([o.p for o in obs], dtype=float)
    em = np.array([o.em for o in obs], dtype=float)
    q = np.array([np.nan if o.q_obs is None else o.q_obs for o in obs], dtype=float)
    return obs, times, p, em, q


def initial_values(ds: Dataset) -> List[float]:
    st = ds.initial_state or {}
    return [float(st.get(k, v)) for k, v in zip(INITIAL_KEYS, [20, 20, 0, 25, 0.5, 3, 6])]


def _build_snapshot(ds: Dataset, scheme: ParamSet, times, p, em, q) -> Dict[str, Any]:
    series = []
    for i in range(len(times)):
        series.append({
            'step': i,
            'time': times[i].strftime('%Y-%m-%d %H:%M'),
            'p': round(float(p[i]), 3),
            'em': round(float(em[i]), 3),
            'q_obs': None if not np.isfinite(q[i]) else round(float(q[i]), 3),
        })
    digest = series_hash(list(p) + list(em) + [0.0 if not np.isfinite(v) else v for v in q])
    return {
        'dataset': {
            'id': ds.id, 'code': ds.code, 'name': ds.name,
            'n_steps': ds.n_steps, 'source_file': ds.source_file,
            'initial_state': dict(ds.initial_state or {}),
            'qc_summary': ds.qc_summary,
            'created_at': ds.created_at.strftime('%Y-%m-%d %H:%M:%S'),
        },
        'param_set': {
            'id': scheme.id, 'name': scheme.name, 'version': scheme.version,
            'params': dict(scheme.params), 'source': scheme.source,
        },
        'thresholds': dict(ds.thresholds or {}),
        'engine': {'model': '三水源新安江 + 马斯京根', 'dt_hours': DT_H,
                   'area_km2': AREA_KM2, 'u_conv': U_CONV},
        'series': series,
        'series_hash': digest,
    }


def create_forecast(db: Session, dataset_id: int, scheme_id: Optional[int] = None,
                    correction_enabled: bool = False, correction_window: int = 8,
                    mode: str = 'manual', operator: str = 'operator',
                    note: str = '', commit: bool = True) -> ForecastRun:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise DatasetNotFound(f'数据集 {dataset_id} 不存在')
    scheme = get_scheme(db, scheme_id) if scheme_id else get_active(db)
    if scheme is None:
        raise LookupError('没有可用方案，请先创建或激活一个参数方案')

    params = params_from_dict(scheme.params)
    obs, times, p, em, q = dataset_series(ds)
    n = len(times)
    window = max(0, min(int(correction_window), n))
    if not correction_enabled:
        window = 0

    snapshot = _build_snapshot(ds, scheme, times, p, em, q)
    snapshot['options'] = {'correction_enabled': correction_enabled,
                           'correction_window': window, 'mode': mode}

    run = ForecastRun(
        dataset_id=ds.id, dataset_code=ds.code, param_set_id=scheme.id,
        scheme_name=scheme.name, scheme_version=scheme.version,
        kind='deterministic', mode=mode,
        correction_enabled=bool(correction_enabled), correction_window=window,
        input_hash=snapshot['series_hash'], snapshot=jsonable(snapshot),
        status='running', issue_status='pending', operator=operator, note=note,
        created_at=now_local(), finished_at=now_local(),
    )
    db.add(run)
    db.flush()

    t0 = time.perf_counter()
    out = simulate_forecast(
        p, em, initial_values(ds), params, times=times, q_obs=q,
        correction_enabled=correction_enabled, correction_window=window,
    )
    duration_ms = int((time.perf_counter() - t0) * 1000)

    for i in range(n):
        db.add(RunStep(
            run_id=run.id, step=i, time=times[i],
            p=round(float(out.p[i]), 3), em=round(float(out.em[i]), 3),
            q_sim=round(float(out.q_sim[i]), 3), q_corr=round(float(out.q_corr[i]), 3),
            q_obs=None if not np.isfinite(out.q_obs[i]) else round(float(out.q_obs[i]), 3),
        ))

    full = evaluate_output(out, 0)
    lead = evaluate_output(out, window)
    effect = None
    if correction_enabled and window > 0:
        base = simulate_forecast(p, em, initial_values(ds), params, times=times, q_obs=q,
                                 correction_enabled=False, correction_window=0)
        effect = compare_metrics(base, out, window)

    peak = float(np.nanmax(out.q_corr))
    peak_idx = int(np.nanargmax(out.q_corr))
    level = classify_level(peak, ds.thresholds)
    metrics = {
        'peak': round(peak, 3),
        'peak_time': times[peak_idx].strftime('%Y-%m-%d %H:%M'),
        'Z': round(water_level(peak, ds.thresholds), 3),
        'level': level,
        'DC': lead.get('DC'),
        'RMSE': lead.get('RMSE'),
        'lead_n': lead.get('n'),
        'full': full,
        'lead': lead,
        'correction': {
            'enabled': bool(correction_enabled),
            'window': window,
            'applied': len(out.corrections),
            'factor': (out.corrections[-1]['factor'] if out.corrections else None),
            'effect': effect,
        },
        'duration_ms': duration_ms,
    }

    run.status = 'success'
    run.finished_at = now_local()
    run.duration_ms = duration_ms
    run.metrics = jsonable(metrics)
    run.lead_metrics = jsonable(lead)

    alert = create_alert(db, run, peak, ds.thresholds, actor=operator)
    if alert is not None:
        metrics['alert_id'] = alert.id
        metrics['alert_level'] = alert.level
        run.metrics = jsonable(metrics)

    log_action(db, operator, 'forecast.create', 'forecast', str(run.id),
               {'dataset': ds.code, 'scheme': f'{scheme.name} v{scheme.version}',
                'mode': mode, 'peak': round(peak, 3), 'level': level,
                'correction': bool(correction_enabled), 'window': window,
                'series_hash': snapshot['series_hash']}, commit=False)
    if commit:
        db.commit()
        db.refresh(run)
    else:
        db.flush()
    return run


def list_runs(db: Session, dataset_code: Optional[str] = None,
              kind: Optional[str] = None, limit: int = 50,
              offset: int = 0) -> List[ForecastRun]:
    stmt = select(ForecastRun).order_by(ForecastRun.id.desc())
    if dataset_code:
        stmt = stmt.where(ForecastRun.dataset_code == dataset_code)
    if kind:
        stmt = stmt.where(ForecastRun.kind == kind)
    stmt = stmt.limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get_run(db: Session, run_id: int) -> ForecastRun:
    run = db.get(ForecastRun, run_id)
    if run is None:
        raise LookupError(f'预报 {run_id} 不存在')
    return run
