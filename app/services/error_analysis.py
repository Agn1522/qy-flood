"""UC3 历史场次复盘：逐时段误差分析（JSON + CSV 导出）。"""
from __future__ import annotations

import csv
import io
import math
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.services.forecast import get_run


def analyze_run(db: Session, run_id: int) -> Dict[str, Any]:
    run = get_run(db, run_id)
    rows: List[Dict[str, Any]] = []
    for s in run.steps:
        obs = s.q_obs
        sim = s.q_corr
        if obs is None:
            err = abs_err = rel = None
        else:
            err = round(float(sim) - float(obs), 3)
            abs_err = round(abs(err), 3)
            rel = None if float(obs) == 0 else round(err / float(obs) * 100.0, 2)
        rows.append({
            'step': s.step,
            'time': s.time.strftime('%Y-%m-%d %H:%M'),
            'p': s.p, 'em': s.em,
            'q_obs': obs, 'q_sim': s.q_sim, 'q_corr': sim,
            'error': err, 'abs_error': abs_err, 'rel_error_pct': rel,
        })

    valid = [r for r in rows if r['error'] is not None]
    n = len(valid)
    metrics = run.metrics or {}
    if n:
        rmse = math.sqrt(sum(r['error'] ** 2 for r in valid) / n)
        mae = sum(abs(r['error']) for r in valid) / n
        bias = sum(r['error'] for r in valid) / n
        max_abs = max(valid, key=lambda r: r['abs_error'])
        obs_peak = max(valid, key=lambda r: r['q_obs'] or 0)
        sim_peak = max(valid, key=lambda r: r['q_corr'] or 0)
    else:
        rmse = mae = bias = None
        max_abs = obs_peak = sim_peak = None

    summary = {
        'n': n,
        'RMSE': round(rmse, 3) if rmse is not None else None,
        'MAE': round(mae, 3) if mae is not None else None,
        'bias': round(bias, 3) if bias is not None else None,
        'DC': metrics.get('DC'),
        'max_abs_error': max_abs,
        'obs_peak': {'step': obs_peak['step'], 'time': obs_peak['time'],
                     'q_obs': obs_peak['q_obs']} if obs_peak else None,
        'sim_peak': {'step': sim_peak['step'], 'time': sim_peak['time'],
                     'q_corr': sim_peak['q_corr']} if sim_peak else None,
        'peak_error_pct': (round((sim_peak['q_corr'] - obs_peak['q_obs'])
                                 / obs_peak['q_obs'] * 100.0, 2)
                           if obs_peak and sim_peak and obs_peak['q_obs'] else None),
    }
    return {
        'run': {
            'id': run.id, 'dataset_code': run.dataset_code, 'kind': run.kind,
            'mode': run.mode, 'scheme': f'{run.scheme_name} v{run.scheme_version}',
            'correction_enabled': run.correction_enabled,
            'correction_window': run.correction_window,
            'issue_status': run.issue_status or 'pending',
            'created_at': run.created_at.strftime('%Y-%m-%d %H:%M:%S'),
        },
        'summary': summary,
        'rows': rows,
    }


CSV_HEADER = ['序号', '时间', '面雨量P(mm)', '实测流量Q(m3/s)',
              '预报流量(未校正,m3/s)', '预报流量(采用,m3/s)',
              '误差(预报-实测,m3/s)', '绝对误差(m3/s)', '相对误差(%)']


def export_csv(db: Session, run_id: int) -> str:
    data = analyze_run(db, run_id)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\r\n')
    writer.writerow(CSV_HEADER)
    for r in data['rows']:
        writer.writerow([
            r['step'], r['time'], r['p'], '' if r['q_obs'] is None else r['q_obs'],
            r['q_sim'], r['q_corr'],
            '' if r['error'] is None else r['error'],
            '' if r['abs_error'] is None else r['abs_error'],
            '' if r['rel_error_pct'] is None else r['rel_error_pct'],
        ])
    return '\ufeff' + buf.getvalue()
