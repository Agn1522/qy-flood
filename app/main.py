"""FastAPI 应用入口：建表、铺设黄金数据、启动调度、挂载工作台。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import config
from app.routers import (alerts, datasets, forecasts, qc_alerts, scenarios,
                         schemes, system)
from app.services.bootstrap import seed_if_empty
from app.services.scheduler import shutdown_scheduler, start_scheduler
from db.session import SessionLocal, init_db

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s %(levelname)s [%(name)s] %(message)s')


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_if_empty(db)
    finally:
        db.close()
    start_scheduler()
    try:
        yield
    finally:
        shutdown_scheduler()


def create_app() -> FastAPI:
    app = FastAPI(
        title=config.APP_NAME,
        version=config.APP_VERSION,
        description='青河流域洪水预报系统（二期）：数据质控、预报流水线、结果管理、'
                    '方案版本化、全流程留痕，以及实时校正/预警推送/集合预报/Web 工作台。',
        lifespan=lifespan,
    )
    for module in (system, datasets, schemes, forecasts, alerts, qc_alerts, scenarios):
        app.include_router(module.router)

    if config.WEB_DIR.exists():
        app.mount('/', StaticFiles(directory=str(config.WEB_DIR), html=True), name='web')
    return app


app = create_app()
