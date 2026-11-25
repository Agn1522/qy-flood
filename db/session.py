"""数据库引擎与会话。SQLite 单文件，启动时自动建表。"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

BASE_DIR = Path(__file__).resolve().parents[1]


def _database_url() -> str:
    url = os.getenv('QY_DATABASE_URL')
    if url:
        return url
    path = BASE_DIR / 'data' / 'app.db'
    path.parent.mkdir(parents=True, exist_ok=True)
    return f'sqlite:///{path.as_posix()}'


DATABASE_URL = _database_url()

_connect_args = {'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {}
engine = create_engine(DATABASE_URL, future=True, connect_args=_connect_args,
                       pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False,
                            class_=Session)


if DATABASE_URL.startswith('sqlite') and not DATABASE_URL.endswith(':memory:'):
    db_file = DATABASE_URL.split('sqlite:///', 1)[-1]
    Path(db_file).parent.mkdir(parents=True, exist_ok=True)


@event.listens_for(engine, 'connect')
def _sqlite_pragma(dbapi_conn, _record):
    """打开外键约束，保证删除数据集时级联清理观测/情景。"""
    if isinstance(dbapi_conn, sqlite3.Connection):
        cur = dbapi_conn.cursor()
        cur.execute('PRAGMA foreign_keys=ON')
        cur.close()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from .models import Base
    Base.metadata.create_all(bind=engine)
