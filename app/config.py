"""运行期配置：全部可通过环境变量覆盖，便于容器化部署。"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = Path(os.getenv('QY_FIXTURES_DIR', BASE_DIR / 'fixtures' / 'golden'))
WEB_DIR = Path(os.getenv('QY_WEB_DIR', BASE_DIR / 'web'))

APP_NAME = '青河流域洪水预报系统'
APP_VERSION = '2.0.0'

# 首次启动自动铺设黄金数据集与两套参数方案，便于一键演示
AUTO_SEED = os.getenv('QY_AUTO_SEED', '1') != '0'
GOLDEN_EVENT_CODES = ['event2', 'event4', 'event1_qc_demo']

# M2 定时起报（默认每天 06:00 对 event2 起报一次）
SCHEDULER_ENABLED = os.getenv('QY_SCHEDULER_ENABLED', '1') != '0'
SCHEDULER_HOUR = int(os.getenv('QY_SCHEDULER_HOUR', '6'))
SCHEDULER_MINUTE = int(os.getenv('QY_SCHEDULER_MINUTE', '0'))
AUTO_DATASET_CODE = os.getenv('QY_AUTO_DATASET', 'event2')
AUTO_SCHEME_NAME = os.getenv('QY_AUTO_SCHEME', '一期率定方案')
AUTO_CORRECTION_WINDOW = int(os.getenv('QY_AUTO_CORRECTION_WINDOW', '8'))

# UC5 数据质量巡检（每 5 分钟自动巡检一次，入库时即时检查）
QC_PATROL_ENABLED = os.getenv('QY_QC_PATROL_ENABLED', '1') != '0'
QC_PATROL_MINUTES = int(os.getenv('QY_QC_PATROL_MINUTES', '5'))

# O2 通知：控制台日志始终可用；配置 webhook 后额外推送
WEBHOOK_URL = os.getenv('QY_WEBHOOK_URL', '')
ALERT_WARN_Q = 500.0
ALERT_GUAR_Q = 900.0
