"""UC5 数据质量巡检：入库即时检查 + 定时巡检，发现缺测/异常自动告警值班人员。

- 入库时（ingest）立即检查，问题数据集在数秒内产生告警，满足“异常 5 min 内告警”；
- APScheduler 每 QY_QC_PATROL_MINUTES（默认 5）分钟巡检全部数据集；
- 同一数据集、同一批问题（signature 相同）只告警一次，避免重复打扰；
- 通知通道：控制台日志始终可用，配置 QY_WEBHOOK_URL 后同时 POST 值班群。
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.services.alerts import post_webhook
from app.services.audit import log_action
from db.models import Dataset, QcAlert, now_local

logger = logging.getLogger('qy.qc')


def _signature(ds: Dataset) -> str:
    summary = ds.qc_summary or {}
    raw = json.dumps({
        'code': ds.code,
        'issues_total': summary.get('issues_total'),
        'by_type': summary.get('by_type'),
        'flagged_steps': summary.get('flagged_steps'),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:32]


def raise_if_needed(db: Session, ds: Dataset, source: str = 'ingest',
                    actor: str = 'system') -> Optional[QcAlert]:
    """数据集存在质控问题时生成一条告警；无问题或同批问题已告警则返回 None。"""
    summary = ds.qc_summary or {}
    issues = int(summary.get('issues_total') or 0)
    if issues <= 0:
        return None
    signature = _signature(ds)
    exists = db.scalar(select(QcAlert.id).where(
        QcAlert.dataset_id == ds.id, QcAlert.signature == signature).limit(1))
    if exists is not None:
        return None

    by_type: Dict[str, Any] = summary.get('by_type') or {}
    parts = '、'.join(f'{k} {v} 处' for k, v in by_type.items() if v)
    flagged = int(summary.get('flagged_steps') or 0)
    message = (f'{ds.code} 数据质量巡检：发现 {issues} 处异常（{parts or "见质控明细"}），'
               f'可疑时段 {flagged} 个，请值班人员核查处理。')
    payload = {
        'event': 'qc_alert', 'dataset': ds.code, 'dataset_id': ds.id,
        'issues_total': issues, 'by_type': by_type, 'flagged_steps': flagged,
        'source': source, 'message': message,
    }
    sent = post_webhook(payload)
    alert = QcAlert(
        dataset_id=ds.id, dataset_code=ds.code, issues_total=issues,
        flagged_steps=flagged, by_type=by_type, signature=signature,
        message=message,
        channel='console+webhook' if config.WEBHOOK_URL else 'console',
        delivery='sent' if sent else 'logged',
        source=source, created_at=now_local(),
    )
    db.add(alert)
    db.flush()
    logger.warning('[数据质控告警] %s', message)
    log_action(db, actor, 'qc.alert', 'qc_alert', str(alert.id),
               {'dataset': ds.code, 'issues_total': issues, 'source': source,
                'delivery': alert.delivery}, commit=False)
    return alert


def patrol(db: Session, actor: str = 'qc-patrol', source: str = 'scheduled',
           commit: bool = True) -> Dict[str, Any]:
    """巡检全部数据集，返回扫描数与本次新产生的告警。"""
    datasets = list(db.scalars(select(Dataset).order_by(Dataset.id)))
    created: List[QcAlert] = []
    for ds in datasets:
        alert = raise_if_needed(db, ds, source=source, actor=actor)
        if alert is not None:
            created.append(alert)
    log_action(db, actor, 'qc.patrol', 'dataset', 'all',
               {'scanned': len(datasets), 'created': len(created), 'source': source},
               commit=False)
    if commit:
        db.commit()
    return {'scanned': len(datasets), 'created': created,
            'created_count': len(created)}


def list_qc_alerts(db: Session, unacked_only: bool = False, dataset_code: Optional[str] = None,
                   limit: int = 50) -> List[QcAlert]:
    stmt = select(QcAlert).order_by(QcAlert.id.desc()).limit(limit)
    if unacked_only:
        stmt = stmt.where(QcAlert.acked_at.is_(None))
    if dataset_code:
        stmt = stmt.where(QcAlert.dataset_code == dataset_code)
    return list(db.scalars(stmt))


def ack_qc_alert(db: Session, alert_id: int, actor: str = 'operator') -> QcAlert:
    alert = db.get(QcAlert, alert_id)
    if alert is None:
        raise LookupError(f'质控告警 {alert_id} 不存在')
    alert.acked_at = datetime.now()
    alert.ack_by = actor
    log_action(db, actor, 'qc.ack', 'qc_alert', str(alert.id),
               {'dataset': alert.dataset_code}, commit=False)
    return alert
