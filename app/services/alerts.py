"""O2 预警：超警自动判别与消息通知（控制台 + 可选 Webhook）。

UC2 约束：预报产品未经签发不得对外发布。因此起报时预警仅入库留痕（
``published=False``，控制台内部提示），待预报签发并发布后才推送 Webhook 并标记发布。
"""
from __future__ import annotations

import json
import logging
import urllib.request
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app import config
from app.services.audit import log_action
from core.adapter import LEVEL_NORMAL, classify_level
from db.models import Alert, now_local

logger = logging.getLogger('qy.alert')


def post_webhook(payload: Dict[str, Any]) -> bool:
    """向 QY_WEBHOOK_URL 投递 JSON；未配置或失败返回 False。"""
    if not config.WEBHOOK_URL:
        return False
    try:
        req = urllib.request.Request(
            config.WEBHOOK_URL,
            data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=3) as resp:  # noqa: S310
            return 200 <= resp.status < 300
    except Exception as exc:  # noqa: BLE001
        logger.warning('webhook 推送失败: %s', exc)
        return False


def _alert_payload(alert: Alert) -> Dict[str, Any]:
    return {
        'event': 'flood_alert', 'level': alert.level, 'dataset': alert.dataset_code,
        'run_id': alert.run_id, 'peak': alert.peak,
        'warn_q': alert.warn_q, 'guar_q': alert.guar_q,
        'p_guar': alert.p_guar, 'message': alert.message,
    }


def create_alert(db: Session, run, peak: float, thresholds: Dict[str, Any],
                 p_guar: Optional[float] = None, level: Optional[str] = None,
                 probability: Optional[float] = None, actor: str = 'system'):
    """按洪峰（或集合超保证概率）判别并落库一条待发布预警；正常则不建。"""
    level = level or classify_level(peak, thresholds)
    if level == LEVEL_NORMAL:
        return None

    if p_guar is not None:
        message = (f'{run.dataset_code} 集合预报：中位洪峰 {peak:.1f} m³/s，'
                   f'超保证概率 {p_guar * 100:.0f}%，预警等级 {level}')
    else:
        message = (f'{run.dataset_code} 预报洪峰 {peak:.1f} m³/s，'
                   f'超过{"保证" if level == "超保证" else "警戒"}流量 '
                   f'{thresholds["guar_q" if level == "超保证" else "warn_q"]:.0f} m³/s，'
                   f'预警等级 {level}')

    alert = Alert(
        run_id=run.id, dataset_code=run.dataset_code, level=level,
        peak=round(float(peak), 3), warn_q=float(thresholds['warn_q']),
        guar_q=float(thresholds['guar_q']), p_guar=p_guar,
        message=message, channel='console', delivery='logged', published=False,
        created_at=now_local(),
    )
    db.add(alert)
    db.flush()
    logger.warning('[预警·待签发发布] %s', message)
    log_action(db, actor, 'alert.create', 'alert', str(alert.id),
               {'run_id': run.id, 'level': level, 'peak': float(peak),
                'published': False, 'delivery': alert.delivery}, commit=False)
    return alert


def publish_alert(db: Session, alert: Alert, actor: str = '值班长') -> Alert:
    """将已签发预报的预警对外发布：推送 Webhook（如配置）并更新发布的留痕字段。"""
    if alert.published:
        return alert
    sent = post_webhook(_alert_payload(alert))
    alert.channel = 'console+webhook' if config.WEBHOOK_URL else 'console'
    alert.delivery = 'sent' if sent else 'logged'
    alert.published = True
    alert.published_at = now_local()
    logger.warning('[预警·已发布] %s', alert.message)
    log_action(db, actor, 'alert.publish', 'alert', str(alert.id),
               {'run_id': alert.run_id, 'level': alert.level,
                'channel': alert.channel, 'delivery': alert.delivery}, commit=False)
    return alert


def ack_alert(db: Session, alert_id: int, actor: str = 'operator'):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise LookupError(f'预警 {alert_id} 不存在')
    alert.acked_at = datetime.now()
    alert.ack_by = actor
    log_action(db, actor, 'alert.ack', 'alert', str(alert.id),
               {'level': alert.level}, commit=False)
    return alert
