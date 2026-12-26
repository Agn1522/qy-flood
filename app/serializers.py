"""ORM → API 字典的统一序列化，避免在路由里重复拼装。"""
from __future__ import annotations

from typing import Any, Dict, List

from db.models import (Alert, AuditLog, Dataset, ForecastRun, Observation,
                       ParamSet, QcAlert, RunStep, Scenario)


def _dt(v) -> str | None:
    return v.strftime('%Y-%m-%d %H:%M:%S') if v else None


def observation_dict(o: Observation, include_stations: bool = True) -> Dict[str, Any]:
    data = {
        'id': o.id, 'step': o.step, 'time': _dt(o.time),
        'p': o.p, 'em': o.em, 'q_obs': o.q_obs,
        'status': o.status, 'flags': o.flags,
    }
    if include_stations:
        data['p_stations'] = o.p_stations
        data['raw'] = o.raw
    return data


def dataset_dict(ds: Dataset, include_obs: bool = False,
                 only_flagged: bool = False) -> Dict[str, Any]:
    data = {
        'id': ds.id, 'code': ds.code, 'name': ds.name, 'basin': ds.basin,
        'area_km2': ds.area_km2, 'dt_hours': ds.dt_hours,
        'source_file': ds.source_file, 'n_steps': ds.n_steps,
        'initial_state': ds.initial_state, 'thresholds': ds.thresholds,
        'qc_summary': ds.qc_summary, 'notes': ds.notes,
        'created_at': _dt(ds.created_at), 'peak_obs': ds.peak_obs,
    }
    if include_obs:
        obs: List[Observation] = list(ds.observations)
        if only_flagged:
            obs = [o for o in obs if o.flags]
        data['observations'] = [observation_dict(o) for o in obs]
    return data


def scheme_dict(s: ParamSet) -> Dict[str, Any]:
    return {
        'id': s.id, 'name': s.name, 'version': s.version, 'params': s.params,
        'is_active': s.is_active, 'source': s.source, 'notes': s.notes,
        'created_at': _dt(s.created_at),
    }


def step_dict(s: RunStep) -> Dict[str, Any]:
    return {
        'step': s.step, 'time': _dt(s.time), 'p': s.p, 'em': s.em,
        'q_sim': s.q_sim, 'q_corr': s.q_corr, 'q_obs': s.q_obs,
        'q_lower': s.q_lower, 'q_upper': s.q_upper,
    }


def alert_dict(a: Alert) -> Dict[str, Any]:
    return {
        'id': a.id, 'run_id': a.run_id, 'dataset_code': a.dataset_code,
        'level': a.level, 'peak': a.peak, 'warn_q': a.warn_q, 'guar_q': a.guar_q,
        'p_guar': a.p_guar, 'message': a.message, 'channel': a.channel,
        'delivery': a.delivery, 'published': bool(a.published),
        'published_at': _dt(a.published_at), 'created_at': _dt(a.created_at),
        'acked_at': _dt(a.acked_at), 'ack_by': a.ack_by,
        'acked': a.acked_at is not None,
    }


def qc_alert_dict(a: QcAlert) -> Dict[str, Any]:
    return {
        'id': a.id, 'dataset_id': a.dataset_id, 'dataset_code': a.dataset_code,
        'issues_total': a.issues_total, 'flagged_steps': a.flagged_steps,
        'by_type': a.by_type, 'message': a.message, 'channel': a.channel,
        'delivery': a.delivery, 'source': a.source,
        'created_at': _dt(a.created_at), 'acked_at': _dt(a.acked_at),
        'ack_by': a.ack_by, 'acked': a.acked_at is not None,
    }


def run_brief(run: ForecastRun) -> Dict[str, Any]:
    m = run.metrics or {}
    return {
        'id': run.id, 'dataset_id': run.dataset_id, 'dataset_code': run.dataset_code,
        'param_set_id': run.param_set_id, 'scheme_name': run.scheme_name,
        'scheme_version': run.scheme_version, 'kind': run.kind, 'mode': run.mode,
        'status': run.status, 'peak': m.get('peak'), 'level': m.get('level'),
        'DC': m.get('DC'), 'RMSE': m.get('RMSE'),
        'correction_enabled': run.correction_enabled,
        'correction_window': run.correction_window,
        'ensemble_members': run.ensemble_members,
        'operator': run.operator, 'note': run.note,
        'created_at': _dt(run.created_at),
        'duration_ms': run.duration_ms,
        'alert_level': m.get('alert_level'),
        'issue_status': run.issue_status or 'pending',
        'issued_by': run.issued_by,
        'issued_at': _dt(run.issued_at),
        'product_no': run.product_no,
        'published_by': run.published_by,
        'published_at': _dt(run.published_at),
    }


def run_detail(run: ForecastRun) -> Dict[str, Any]:
    data = run_brief(run)
    data.update({
        'metrics': run.metrics,
        'lead_metrics': run.lead_metrics,
        'input_hash': run.input_hash,
        'issue_note': run.issue_note,
        'snapshot_options': (run.snapshot or {}).get('options', {}),
        'steps': [step_dict(s) for s in run.steps],
        'alerts': [alert_dict(a) for a in run.alerts],
        'finished_at': _dt(run.finished_at),
    })
    return data


def scenario_dict(sc: Scenario) -> Dict[str, Any]:
    return {
        'id': sc.id, 'dataset_id': sc.dataset_id, 'code': sc.code,
        'base_event': sc.base_event, 'scale': sc.scale, 'shift': sc.shift,
        'note': sc.note,
    }


def audit_dict(a: AuditLog) -> Dict[str, Any]:
    return {
        'id': a.id, 'ts': _dt(a.ts), 'actor': a.actor, 'action': a.action,
        'object_type': a.object_type, 'object_id': a.object_id, 'detail': a.detail,
    }
