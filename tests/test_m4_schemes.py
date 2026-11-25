"""M4：方案版本化、激活切换与删除保护。"""
from __future__ import annotations

from conftest import active_scheme, dataset_id, make_run


def _params(client, **overrides):
    p = dict(active_scheme(client)['params'])
    p.update(overrides)
    return p


def test_create_scheme_is_new_version(client):
    resp = client.post('/api/schemes', json={
        'name': '测试方案', 'params': _params(client), 'notes': '单元测试'})
    assert resp.status_code == 201, resp.text
    s = resp.json()
    assert s['version'] == 1
    assert s['is_active'] is False          # 已有激活方案，不抢占

    again = client.post('/api/schemes', json={'name': '测试方案', 'params': _params(client)})
    assert again.status_code == 201
    assert again.json()['version'] == 2


def test_update_params_creates_new_version(client):
    s = client.post('/api/schemes', json={'name': '版本方案', 'params': _params(client)}).json()
    resp = client.put(f"/api/schemes/{s['id']}", json={'params': _params(client, K=0.75),
                                                      'notes': '调整 K'})
    assert resp.status_code == 200, resp.text
    new = resp.json()
    assert new['id'] != s['id']
    assert new['name'] == '版本方案'
    assert new['version'] == 2
    assert new['params']['K'] == 0.75
    assert new['notes'] == '调整 K'
    # 旧版本仍保留在历史中
    versions = [x['version'] for x in client.get('/api/schemes').json()['items']
                if x['name'] == '版本方案']
    assert versions == [1, 2]


def test_activate_switches_scheme(client):
    s = client.post('/api/schemes', json={'name': '可激活方案', 'params': _params(client)}).json()
    resp = client.post(f"/api/schemes/{s['id']}/activate")
    assert resp.status_code == 200
    assert client.get('/api/schemes').json()['active_id'] == s['id']
    assert resp.json()['is_active'] is True


def test_invalid_params_rejected(client):
    bad = _params(client, K=2.0)
    assert client.post('/api/schemes', json={'name': '越界', 'params': bad}).status_code == 422

    missing = _params(client)
    missing.pop('KE')
    r = client.post('/api/schemes', json={'name': '缺参', 'params': missing})
    assert r.status_code == 422
    assert '缺少参数' in r.json()['detail']


def test_delete_scheme_rules(client):
    ds = dataset_id(client, 'event4')
    s = client.post('/api/schemes', json={'name': '被引用', 'params': _params(client)}).json()
    make_run(client, ds, scheme_id=s['id'])
    assert client.delete(f"/api/schemes/{s['id']}").status_code == 409

    free = client.post('/api/schemes', json={'name': '未引用', 'params': _params(client)}).json()
    assert client.delete(f"/api/schemes/{free['id']}").status_code == 200
    assert client.get(f"/api/schemes/{free['id']}").status_code == 404
