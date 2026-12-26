"""O3 集合预报：多情景并行模拟 + 置信区间 + 超警概率。"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.alerts import create_alert
from app.services.audit import log_action
from app.services.forecast import (_build_snapshot, dataset_series,
                                   initial_values)
from app.services.schemes import get_active, get_scheme
from app.services.util import jsonable
from core.adapter import (ensemble_metrics, evaluate_output, params_from_dict,
                          run_ensemble, water_level)
from db.models import Dataset, ForecastRun, RunStep, Scenario, now_local


def list_scenarios(db: Session, dataset_id: int) -> List[Scenario]:
    return list(db.scalars(select(Scenario).where(Scenario.dataset_id == dataset_id)
                           .order_by(Scenario.code)))


def create_ensemble(db: Session, dataset_id: int, scheme_id: Optional[int] = None,
                    scenario_codes: Optional[List[str]] = None,
                    correction_enabled: bool = False, correction_window: int = 8,
                    mode: str = 'manual', operator: str = 'operator',
                    note: str = '', max_workers: int = 8,
                    commit: bool = True) -> ForecastRun:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise LookupError(f'数据集 {dataset_id} 不存在')
    scheme = get_scheme(db, scheme_id) if scheme_id else get_active(db)
    if scheme is None:
        raise LookupError('没有可用方案，请先创建或激活一个参数方案')

    scenarios = list_scenarios(db, ds.id)
    if scenario_codes:
        wanted = set(scenario_codes)
        scenarios = [s for s in scenarios if s.code in wanted]
    if not scenarios:
        raise ValueError('该数据集未配置集合预报情景（仅 event2 提供 15 个情景）')

    params = params_from_dict(scheme.params)
    obs, times, p, em, q = dataset_series(ds)
    n = len(times)
    window = max(0, min(int(correction_window), n))
    if not correction_enabled:
        window = 0

    snapshot = _build_snapshot(ds, scheme, times, p, em, q)
    snapshot['options'] = {'correction_enabled': correction_enabled,
                           'correction_window': window, 'mode': mode}
    snapshot['scenarios'] = [{'code': s.code, 'scale': s.scale, 'shift': s.shift}
                             for s in scenarios]

    run = ForecastRun(
        dataset_id=ds.id, dataset_code=ds.code, param_set_id=scheme.id,
        scheme_name=scheme.name, scheme_version=scheme.version,
        kind='ensemble', mode=mode, ensemble_members=len(scenarios),
        correction_enabled=bool(correction_enabled), correction_window=window,
        input_hash=snapshot['series_hash'], snapshot=jsonable(snapshot),
        status='running', issue_status='pending', operator=operator, note=note,
        created_at=now_local(), finished_at=now_local(),
    )
    db.add(run)
    db.flush()

    t0 = time.perf_counter()
    ens = run_ensemble(
        p, em, initial_values(ds), params,
        [{'code': s.code, 'scale': s.scale, 'shift': s.shift} for s in scenarios],
        times=times, q_obs=q, correction_enabled=correction_enabled,
        correction_window=window, max_workers=max_workers,
    )
    duration_ms = int((time.perf_counter() - t0) * 1000)

    median, lower, upper = ens['median'], ens['lower'], ens['upper']
    for i in range(n):
        db.add(RunStep(
            run_id=run.id, step=i, time=times[i],
            p=round(float(p[i]), 3), em=round(float(em[i]), 3),
            q_sim=round(float(median[i]), 3), q_corr=round(float(median[i]), 3),
            q_obs=None if not np.isfinite(q[i]) else round(float(q[i]), 3),
            q_lower=round(float(lower[i]), 3), q_upper=round(float(upper[i]), 3),
        ))

    stats = ensemble_metrics(ens, ds.thresholds)
    peak = float(stats['peak_median'])
    peak_idx = int(np.argmax(median))
    median_series = type('_S', (), {'q_obs': q, 'q_corr': median})()
    lead = evaluate_output(median_series, window)  # type: ignore[arg-type]
    metrics = {
        **stats,
        'peak': round(peak, 3),
        'peak_time': times[peak_idx].strftime('%Y-%m-%d %H:%M'),
        'DC': lead.get('DC'),
        'RMSE': lead.get('RMSE'),
        'median_eval': lead,
        'correction': {'enabled': bool(correction_enabled), 'window': window},
        'duration_ms': duration_ms,
        'scenario_peaks': stats['scenario_peaks'],
    }

    run.status = 'success'
    run.finished_at = now_local()
    run.duration_ms = duration_ms
    run.metrics = jsonable(metrics)
    run.lead_metrics = jsonable(lead)

    alert = None
    if stats['p_warn'] >= 0.5:
        level = '超保证' if stats['p_guar'] >= 0.5 else '超警戒'
        alert = create_alert(db, run, peak, ds.thresholds,
                             p_guar=stats['p_guar'], level=level,
                             probability=stats['p_warn'], actor=operator)
    if alert is not None:
        metrics['alert_id'] = alert.id
        metrics['alert_level'] = alert.level
        run.metrics = jsonable(metrics)

    log_action(db, operator, 'forecast.ensemble', 'forecast', str(run.id),
               {'dataset': ds.code, 'scheme': f'{scheme.name} v{scheme.version}',
                'members': len(scenarios), 'peak_median': round(peak, 3),
                'p_warn': stats['p_warn'], 'p_guar': stats['p_guar']}, commit=False)
    if commit:
        db.commit()
        db.refresh(run)
    else:
        db.flush()
    return run
