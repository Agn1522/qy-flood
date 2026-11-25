"""M2 预报流水线（手动/定时）与 M3 结果管理。"""
from __future__ import annotations

import pytest
from conftest import active_scheme, dataset_id, make_run


def test_manual_forecast_and_result(client):
    ds = dataset_id(client, 'event4')
    run = make_run(client, ds)
    assert run['status'] == 'success'
    assert run['kind'] == 'deterministic'
    assert run['mode'] == 'manual'
    assert len(run['steps']) == 40
    assert run['peak'] == 396.641
    assert run['level'] == '正常'
    assert run['DC'] == pytest.approx(0.990667, abs=1e-6)
    assert run['scheme_name'] == '一期率定方案'
    assert run['steps'][0]['q_obs'] == 8.6

    detail = client.get(f"/api/forecasts/{run['id']}").json()
    assert detail['metrics']['peak'] == 396.641
    steps = client.get(f"/api/forecasts/{run['id']}/steps").json()
    assert len(steps['items']) == 40


def test_forecast_list_filters(client):
    ds = dataset_id(client, 'event4')
    make_run(client, ds)
    make_run(client, ds, correction_enabled=True, correction_window=8)
    rows = client.get('/api/forecasts', params={'dataset_code': 'event4'}).json()
    assert rows['total'] == 2
    assert all(r['dataset_code'] == 'event4' for r in rows['items'])


def test_compare_two_runs_with_observed(client):
    ds = dataset_id(client, 'event4')
    a = make_run(client, ds)
    b = make_run(client, ds, correction_enabled=True, correction_window=8)
    data = client.get('/api/forecasts/compare',
                      params={'ids': f"{a['id']},{b['id']}"}).json()
    assert len(data['runs']) == 2
    assert len(data['observed']) == 40
    assert data['observed'][0]['q_obs'] == 8.6
    assert data['thresholds']['warn_q'] == 500.0
    assert data['runs'][1]['correction_enabled'] is True
    assert len(data['runs'][0]['steps']) == 40


def test_compare_rejects_mixed_datasets(client):
    e4 = dataset_id(client, 'event4')
    e2 = dataset_id(client, 'event2')
    a = make_run(client, e4)
    b = make_run(client, e2)
    resp = client.get('/api/forecasts/compare', params={'ids': f"{a['id']},{b['id']}"})
    assert resp.status_code == 422


def test_scheduled_forecast_run_now(client):
    resp = client.post('/api/system/scheduler/run-now')
    assert resp.status_code == 201, resp.text
    body = resp.json()
    run = body['run']
    assert body['mode'] == 'scheduled'
    assert run['mode'] == 'scheduled'
    assert run['dataset_code'] == 'event2'
    assert run['correction_enabled'] is True
    assert run['correction_window'] == 8
    assert run['operator'] == 'scheduler'


def test_health_and_scheduler_status(client):
    assert client.get('/api/health').json()['status'] == 'ok'
    status = client.get('/api/system/scheduler').json()
    assert status['enabled'] is False          # 测试环境关闭调度器
    assert status['running'] is False
