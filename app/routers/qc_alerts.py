"""UC5 数据质量巡检告警接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.schemas import AckRequest
from app.serializers import qc_alert_dict
from app.services import qc as qc_svc
from db.models import QcAlert
from db.session import get_db

router = APIRouter(prefix='/api/qc-alerts', tags=['UC5 数据质量巡检'])


@router.get('', summary='数据质量告警列表')
def list_qc_alerts(unacked_only: bool = Query(default=False),
                   dataset_code: str | None = Query(default=None),
                   limit: int = Query(default=50, ge=1, le=200),
                   db: Session = Depends(get_db)):
    rows = qc_svc.list_qc_alerts(db, unacked_only=unacked_only,
                                 dataset_code=dataset_code, limit=limit)
    return {'items': [qc_alert_dict(a) for a in rows], 'total': len(rows),
            'unacked': sum(1 for a in rows if a.acked_at is None)}


@router.get('/{alert_id}', summary='数据质量告警详情')
def get_qc_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(QcAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail=f'质控告警 {alert_id} 不存在')
    return qc_alert_dict(alert)


@router.post('/{alert_id}/ack', summary='确认数据质量告警')
def ack_qc_alert(alert_id: int, payload: AckRequest, db: Session = Depends(get_db)):
    try:
        alert = qc_svc.ack_qc_alert(db, alert_id, actor=payload.actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return qc_alert_dict(alert)
