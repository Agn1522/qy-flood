"""O4 Web 工作台与系统接口。"""
from __future__ import annotations


def test_workbench_page_served(client):
    resp = client.get('/')
    assert resp.status_code == 200
    assert 'text/html' in resp.headers['content-type']
    assert '青河流域洪水预报系统' in resp.text
    assert '工作台' in resp.text
    assert '/app.js' in resp.text


def test_static_assets(client):
    assert client.get('/app.js').status_code == 200
    assert client.get('/style.css').status_code == 200


def test_openapi_contains_required_paths(client):
    spec = client.get('/openapi.json').json()
    paths = spec['paths']
    for p in ['/api/datasets', '/api/forecasts', '/api/schemes',
              '/api/alerts', '/api/scenarios', '/api/health',
              '/api/forecasts/compare', '/api/forecasts/{run_id}/replay',
              '/api/forecasts/ensemble']:
        assert p in paths, p
    assert spec['info']['title'] == '青河流域洪水预报系统'


def test_system_info(client):
    info = client.get('/api/system/info').json()
    assert info['counts']['datasets'] == 3
    assert info['counts']['schemes'] == 2
    assert info['active_scheme']['name'] == '一期率定方案'
    assert info['thresholds']['guar_q'] == 900.0
    assert info['app'] == '青河流域洪水预报系统'
