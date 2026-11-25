"""M5 操作留痕：所有写操作统一落审计日志。"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from app.services.util import jsonable
from db.models import AuditLog

ACTIONS = {
    'dataset.ingest', 'dataset.delete',
    'scheme.create', 'scheme.update', 'scheme.activate', 'scheme.delete',
    'forecast.create', 'forecast.ensemble', 'forecast.replay',
    'alert.create', 'alert.ack', 'system.bootstrap', 'scheduler.run',
}


def log_action(db: Session, actor: str, action: str, object_type: str,
               object_id: str = '', detail: Optional[dict] = None,
               commit: bool = False) -> AuditLog:
    entry = AuditLog(
        actor=actor or 'system',
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        detail=jsonable(detail or {}),
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry


def recent_logs(db: Session, object_type: str | None = None,
                object_id: str | None = None, limit: int = 100):
    from sqlalchemy import select
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if object_type:
        stmt = stmt.where(AuditLog.object_type == object_type)
    if object_id is not None:
        stmt = stmt.where(AuditLog.object_id == str(object_id))
    return list(db.scalars(stmt))
