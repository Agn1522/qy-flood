"""UC2 预报产品签发与发布：复核 → 签发 → 生成产品 → 推送并留痕。

状态机：pending（待签发）→ issued（已签发，产品生成）→ published（已发布）。
硬约束“未签发不可发布”：publish_run / build_product 对 pending 状态一律拒绝（409）。
预报产品 = 预报结果 + 签发人 + 签发时间 + 产品编号 + 过程线 + 关联预警。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.serializers import alert_dict, step_dict
from app.services.alerts import publish_alert
from app.services.audit import log_action
from app.services.forecast import get_run
from app.services.util import jsonable
from db.models import Alert, Dataset, ForecastRun, now_local

STATUS_LABELS = {'pending': '待签发', 'issued': '已签发', 'published': '已发布'}


class IssueStateError(ValueError):
    """预报签发/发布状态不允许当前操作（HTTP 409）。"""


def status_of(run: ForecastRun) -> str:
    return run.issue_status or 'pending'


def issue_run(db: Session, run_id: int, actor: str, note: str = '',
              commit: bool = True) -> ForecastRun:
    """值班长复核后签发：记录签发人/时间，生成产品编号，旧状态必须是待签发。"""
    run = get_run(db, run_id)
    actor = (actor or '').strip()
    if not actor:
        raise ValueError('签发人不能为空')
    status = status_of(run)
    if status != 'pending':
        raise IssueStateError(
            f'预报 {run_id} 当前为「{STATUS_LABELS.get(status, status)}」，不能重复签发')
    run.issue_status = 'issued'
    run.issued_by = actor
    run.issued_at = now_local()
    run.issue_note = note or ''
    run.product_no = f'QY-{run.issued_at:%Y%m%d}-{run.id:04d}'
    log_action(db, actor, 'forecast.issue', 'forecast', str(run.id),
               {'product_no': run.product_no,
                'scheme': f'{run.scheme_name} v{run.scheme_version}',
                'peak': (run.metrics or {}).get('peak'),
                'note': run.issue_note}, commit=False)
    if commit:
        db.commit()
        db.refresh(run)
    else:
        db.flush()
    return run


def publish_run(db: Session, run_id: int, actor: str = '值班长',
                commit: bool = True) -> ForecastRun:
    """发布已签发的预报产品：推送关联预警并留痕；未签发不可发布。"""
    run = get_run(db, run_id)
    actor = (actor or '').strip() or run.issued_by or '值班长'
    status = status_of(run)
    if status == 'pending':
        log_action(db, actor, 'forecast.publish.rejected', 'forecast', str(run.id),
                   {'reason': '尚未签发'}, commit=False)
        if commit:
            db.commit()
        raise IssueStateError('预报尚未签发，不可发布')
    if status == 'published':
        raise IssueStateError(f'预报 {run_id} 已发布，无需重复发布')

    alerts = _run_alerts(db, run.id)
    for alert in alerts:
        publish_alert(db, alert, actor=actor)
    run.issue_status = 'published'
    run.published_by = actor
    run.published_at = now_local()
    log_action(db, actor, 'forecast.publish', 'forecast', str(run.id),
               {'product_no': run.product_no, 'alerts': len(alerts),
                'delivery': [a.delivery for a in alerts]}, commit=False)
    if commit:
        db.commit()
        db.refresh(run)
    else:
        db.flush()
    return run


def build_product(db: Session, run_id: int) -> Dict[str, Any]:
    """生成/查看预报产品；未签发时产品不可用。"""
    run = get_run(db, run_id)
    status = status_of(run)
    if status == 'pending':
        raise IssueStateError('预报尚未签发，产品不可用')
    ds = db.get(Dataset, run.dataset_id)
    metrics = run.metrics or {}
    return jsonable({
        'product_no': run.product_no,
        'status': status,
        'status_label': STATUS_LABELS.get(status, status),
        'issued_by': run.issued_by,
        'issued_at': run.issued_at.strftime('%Y-%m-%d %H:%M:%S') if run.issued_at else None,
        'issue_note': run.issue_note,
        'published_by': run.published_by,
        'published_at': run.published_at.strftime('%Y-%m-%d %H:%M:%S') if run.published_at else None,
        'dataset': {'id': run.dataset_id, 'code': run.dataset_code,
                    'name': ds.name if ds else run.dataset_code},
        'scheme': {'id': run.param_set_id, 'name': run.scheme_name,
                   'version': run.scheme_version},
        'kind': run.kind, 'mode': run.mode,
        'result': {
            'peak': metrics.get('peak'), 'peak_time': metrics.get('peak_time'),
            'Z': metrics.get('Z'), 'level': metrics.get('level'),
            'DC': metrics.get('DC'), 'RMSE': metrics.get('RMSE'),
            'alert_level': metrics.get('alert_level'),
        },
        'thresholds': dict(ds.thresholds or {}) if ds else {},
        'input_hash': run.input_hash,
        'alerts': [alert_dict(a) for a in _run_alerts(db, run.id)],
        'steps': [step_dict(s) for s in run.steps],
    })


def _run_alerts(db: Session, run_id: int) -> List[Alert]:
    return list(db.scalars(select(Alert).where(Alert.run_id == run_id).order_by(Alert.id)))
