"""M2 定时起报：APScheduler 每日固定时刻自动跑一场预报。"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from app import config
from app.services.audit import log_action
from app.services.forecast import create_forecast
from app.services.schemes import get_active, get_by_name
from db.models import Dataset, ForecastRun
from db.session import SessionLocal

logger = logging.getLogger('qy.scheduler')
_scheduler = BackgroundScheduler(timezone='Asia/Shanghai')
JOB_ID = 'daily-forecast'


def scheduled_job(db) -> Optional[ForecastRun]:
    ds = db.scalar(select(Dataset).where(Dataset.code == config.AUTO_DATASET_CODE))
    if ds is None:
        logger.warning('定时起报跳过：数据集 %s 不存在', config.AUTO_DATASET_CODE)
        return None
    scheme = get_active(db) or get_by_name(db, config.AUTO_SCHEME_NAME)
    run = create_forecast(
        db, ds.id, scheme.id if scheme else None,
        correction_enabled=True, correction_window=config.AUTO_CORRECTION_WINDOW,
        mode='scheduled', operator='scheduler', note='每日定时起报（APScheduler）',
    )
    log_action(db, 'scheduler', 'scheduler.run', 'forecast', str(run.id),
               {'job': JOB_ID, 'dataset': ds.code,
                'scheme': f'{run.scheme_name} v{run.scheme_version}'}, commit=True)
    logger.info('定时起报完成：run=%s peak=%.1f', run.id, run.metrics.get('peak', 0))
    return run


def _tick() -> None:
    db = SessionLocal()
    try:
        scheduled_job(db)
    except Exception:  # noqa: BLE001
        logger.exception('定时起报失败')
        db.rollback()
    finally:
        db.close()


def start_scheduler() -> None:
    if not config.SCHEDULER_ENABLED:
        logger.info('定时起报已关闭（QY_SCHEDULER_ENABLED=0）')
        return
    if _scheduler.running:
        return
    _scheduler.add_job(
        _tick, CronTrigger(hour=config.SCHEDULER_HOUR, minute=config.SCHEDULER_MINUTE),
        id=JOB_ID, replace_existing=True, name='每日定时起报',
        misfire_grace_time=3600, coalesce=True, max_instances=1,
    )
    _scheduler.start()
    logger.info('定时起报已启动：每天 %02d:%02d（Asia/Shanghai）',
                config.SCHEDULER_HOUR, config.SCHEDULER_MINUTE)


def shutdown_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)


def scheduler_status() -> Dict[str, Any]:
    job = _scheduler.get_job(JOB_ID) if _scheduler.running else None
    next_run = job.next_run_time if job is not None else None
    return {
        'enabled': bool(config.SCHEDULER_ENABLED),
        'running': bool(_scheduler.running),
        'job_id': JOB_ID,
        'cron': f'{config.SCHEDULER_HOUR:02d}:{config.SCHEDULER_MINUTE:02d} 每日',
        'next_run_time': next_run.strftime('%Y-%m-%d %H:%M:%S') if next_run else None,
        'dataset': config.AUTO_DATASET_CODE,
        'correction_window': config.AUTO_CORRECTION_WINDOW,
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
