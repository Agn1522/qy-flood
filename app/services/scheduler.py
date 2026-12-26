"""M2 定时起报：APScheduler 每日固定时刻自动跑一场预报。"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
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
QC_JOB_ID = 'qc-patrol'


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


def _qc_tick() -> None:
    """UC5 定时质控巡检：扫描全部数据集，发现缺测/异常即告警。"""
    from app.services import qc as qc_svc

    db = SessionLocal()
    try:
        result = qc_svc.patrol(db, actor='qc-patrol', source='scheduled')
        logger.info('定时质控巡检完成：扫描 %s 个数据集，新增告警 %s 条',
                    result['scanned'], result['created_count'])
    except Exception:  # noqa: BLE001
        logger.exception('定时质控巡检失败')
        db.rollback()
    finally:
        db.close()


def run_qc_patrol_now(db) -> Dict[str, Any]:
    """手动触发一次质控巡检（供系统接口与演示使用）。"""
    from app.services import qc as qc_svc

    return qc_svc.patrol(db, actor='qc-patrol', source='manual')


def start_scheduler() -> None:
    if not config.SCHEDULER_ENABLED:
        logger.info('定时起报与质控巡检已关闭（QY_SCHEDULER_ENABLED=0）')
        return
    if _scheduler.running:
        return
    _scheduler.add_job(
        _tick, CronTrigger(hour=config.SCHEDULER_HOUR, minute=config.SCHEDULER_MINUTE),
        id=JOB_ID, replace_existing=True, name='每日定时起报',
        misfire_grace_time=3600, coalesce=True, max_instances=1,
    )
    if config.QC_PATROL_ENABLED:
        _scheduler.add_job(
            _qc_tick, IntervalTrigger(minutes=config.QC_PATROL_MINUTES),
            id=QC_JOB_ID, replace_existing=True, name='数据质量定时巡检',
            misfire_grace_time=300, coalesce=True, max_instances=1,
        )
    _scheduler.start()
    logger.info('定时起报已启动：每天 %02d:%02d（Asia/Shanghai）；质控巡检每 %s 分钟',
                config.SCHEDULER_HOUR, config.SCHEDULER_MINUTE, config.QC_PATROL_MINUTES)


def shutdown_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)


def qc_patrol_status() -> Dict[str, Any]:
    job = _scheduler.get_job(QC_JOB_ID) if _scheduler.running else None
    next_run = job.next_run_time if job is not None else None
    return {
        'enabled': bool(config.SCHEDULER_ENABLED and config.QC_PATROL_ENABLED),
        'running': bool(job is not None),
        'job_id': QC_JOB_ID,
        'interval_minutes': config.QC_PATROL_MINUTES,
        'next_run_time': next_run.strftime('%Y-%m-%d %H:%M:%S') if next_run else None,
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }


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
        'qc_patrol': qc_patrol_status(),
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
