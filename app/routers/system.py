"""系统接口：健康检查、运行概览、调度状态、审计日志。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app import config
from app.serializers import audit_dict, qc_alert_dict, run_brief, scheme_dict
from app.services.audit import recent_logs
from app.services.forecast import list_runs
from app.services.loader import load_thresholds
from app.services.scheduler import (qc_patrol_status, run_qc_patrol_now,
                                    scheduled_job, scheduler_status)
from app.services.schemes import get_active
from db.models import Alert, Dataset, ForecastRun, ParamSet, QcAlert
from db.session import get_db

router = APIRouter(prefix='/api', tags=['系统'])


@router.get('/health', summary='健康检查')
def health(db: Session = Depends(get_db)):
    db.execute(text('SELECT 1'))
    return {'status': 'ok', 'app': config.APP_NAME, 'version': config.APP_VERSION}


@router.get('/system/info', summary='系统概览')
def info(db: Session = Depends(get_db)):
    active = get_active(db)
    counts = {
        'datasets': db.scalar(select(func.count(Dataset.id))) or 0,
        'schemes': db.scalar(select(func.count(ParamSet.id))) or 0,
        'runs': db.scalar(select(func.count(ForecastRun.id))) or 0,
        'alerts': db.scalar(select(func.count(Alert.id))) or 0,
        'unacked_alerts': db.scalar(select(func.count(Alert.id))
                                     .where(Alert.acked_at.is_(None))) or 0,
        'qc_alerts': db.scalar(select(func.count(QcAlert.id))) or 0,
        'unacked_qc_alerts': db.scalar(select(func.count(QcAlert.id))
                                        .where(QcAlert.acked_at.is_(None))) or 0,
        'runs_pending_issue': db.scalar(
            select(func.count(ForecastRun.id)).where(
                or_(ForecastRun.issue_status == 'pending',
                    ForecastRun.issue_status.is_(None)))) or 0,
    }
    last = list_runs(db, limit=5)
    return {
        'app': config.APP_NAME, 'version': config.APP_VERSION,
        'counts': counts,
        'active_scheme': scheme_dict(active) if active else None,
        'thresholds': load_thresholds(),
        'scheduler': scheduler_status(),
        'recent_runs': [run_brief(r) for r in last],
        'auto_seed': config.AUTO_SEED,
    }


@router.get('/system/scheduler', summary='定时起报状态')
def get_scheduler():
    return scheduler_status()


@router.post('/system/scheduler/run-now', summary='立即执行一次定时起报', status_code=201)
def run_scheduler_now(db: Session = Depends(get_db)):
    try:
        run = scheduled_job(db)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f'定时起报失败: {exc}') from exc
    if run is None:
        raise HTTPException(status_code=404,
                            detail=f'数据集 {config.AUTO_DATASET_CODE} 不存在，无法起报')
    db.refresh(run)
    return {'mode': 'scheduled', 'run': run_brief(run)}


@router.get('/system/qc-patrol', summary='数据质量巡检状态（UC5）')
def get_qc_patrol():
    return qc_patrol_status()


@router.post('/system/qc-patrol/run-now', summary='立即执行一次数据质量巡检（UC5）')
def run_qc_patrol(db: Session = Depends(get_db)):
    try:
        result = run_qc_patrol_now(db)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f'质控巡检失败: {exc}') from exc
    return {'scanned': result['scanned'],
            'created_count': result['created_count'],
            'created': [qc_alert_dict(a) for a in result['created']]}


@router.get('/audit-logs', summary='操作留痕（M5）')
def audit_logs(object_type: str | None = Query(default=None),
               object_id: str | None = Query(default=None),
               limit: int = Query(default=100, ge=1, le=500),
               db: Session = Depends(get_db)):
    rows = recent_logs(db, object_type=object_type, object_id=object_id, limit=limit)
    return {'items': [audit_dict(a) for a in rows], 'total': len(rows)}
