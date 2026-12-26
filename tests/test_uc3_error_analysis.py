"""UC3：历史场次复盘——误差分析 JSON 与 CSV 导出。"""
from __future__ import annotations

from conftest import dataset_id, make_run


def test_error_analysis_json(client):
    ds = dataset_id(client, 'event4')
    run = make_run(client, ds)
    resp = client.get(f"/api/forecasts/{run['id']}/error-analysis")
    assert resp.status_code == 200
    data = resp.json()
    assert data['run']['dataset_code'] == 'event4'
    assert data['run']['scheme'] == '一期率定方案 v1'
    assert len(data['rows']) == 40

    s = data['summary']
    assert s['n'] == 40
    assert abs(s['RMSE'] - run['RMSE']) < 0.01
    assert s['obs_peak']['q_obs'] == 403.0
    assert s['sim_peak']['q_corr'] == run['peak']
    assert s['max_abs_error']['abs_error'] == max(r['abs_error'] for r in data['rows'])

    first = data['rows'][0]
    assert first['time'] and first['q_obs'] == 8.6
    assert first['error'] == round(first['q_corr'] - first['q_obs'], 3)
    assert first['abs_error'] == abs(first['error'])


def test_error_analysis_csv_export(client):
    ds = dataset_id(client, 'event4')
    run = make_run(client, ds)
    resp = client.get(f"/api/forecasts/{run['id']}/error-analysis", params={'format': 'csv'})
    assert resp.status_code == 200
    assert resp.headers['content-type'].startswith('text/csv')
    assert 'attachment' in resp.headers['content-disposition']
    text = resp.text
    assert text.startswith('\ufeff序号,时间,面雨量P(mm)')
    lines = [l for l in text.lstrip('\ufeff').splitlines() if l.strip()]
    assert len(lines) == 41
    assert lines[1].split(',')[0] == '0'
    assert '396.641' in text


def test_error_analysis_missing_run_404(client):
    assert client.get('/api/forecasts/9999/error-analysis').status_code == 404
    assert client.get('/api/forecasts/9999/error-analysis',
                      params={'format': 'csv'}).status_code == 404
