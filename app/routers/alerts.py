"""O2 预警接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.schemas import AckRequest
from app.serializers import alert_dict
from app.services import alerts as svc
from db.models import Alert
from db.session import get_db

router = APIRouter(prefix='/api/alerts', tags=['O2 预警推送'])


@router.get('', summary='预警列表')
def list_alerts(run_id: int | None = Query(default=None),
                unacked_only: bool = Query(default=False),
                limit: int = Query(default=50, ge=1, le=200),
                db: Session = Depends(get_db)):
    stmt = select(Alert).order_by(Alert.id.desc()).limit(limit)
    if run_id is not None:
        stmt = stmt.where(Alert.run_id == run_id)
    if unacked_only:
        stmt = stmt.where(Alert.acked_at.is_(None))
    rows = list(db.scalars(stmt))
    return {'items': [alert_dict(a) for a in rows], 'total': len(rows),
            'unacked': sum(1 for a in rows if a.acked_at is None)}


@router.get('/{alert_id}', summary='预警详情')
def get_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail=f'预警 {alert_id} 不存在')
    return alert_dict(alert)


@router.post('/{alert_id}/ack', summary='确认预警')
def ack_alert(alert_id: int, payload: AckRequest, db: Session = Depends(get_db)):
    try:
        alert = svc.ack_alert(db, alert_id, actor=payload.actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return alert_dict(alert)
