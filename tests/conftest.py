"""pytest 公共夹具：每个测试用例一套全新的 SQLite 库与已铺设的黄金数据集。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix='qy-flood-test-'))
os.environ['QY_DATABASE_URL'] = f'sqlite:///{(_TMP / "test.db").as_posix()}'
os.environ['QY_SCHEDULER_ENABLED'] = '0'
os.environ['QY_AUTO_SEED'] = '1'

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'fixtures' / 'golden'


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app
    from db.models import Base
    from db.session import engine

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c


def dataset_id(client, code: str) -> int:
    items = client.get('/api/datasets').json()['items']
    for item in items:
        if item['code'] == code:
            return item['id']
    raise AssertionError(f'数据集 {code} 未找到')


def active_scheme(client) -> dict:
    data = client.get('/api/schemes').json()
    for s in data['items']:
        if s['id'] == data['active_id']:
            return s
    raise AssertionError('没有激活方案')


def make_run(client, dataset_id_: int, **kwargs) -> dict:
    payload = {'dataset_id': dataset_id_, 'operator': 'pytest'}
    payload.update(kwargs)
    resp = client.post('/api/forecasts', json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()
