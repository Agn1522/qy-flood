"""O3 集合预报：多情景并行、置信区间与超警概率。"""
from __future__ import annotations

from conftest import dataset_id


def _ensemble(client, ds, **kwargs):
    payload = {'dataset_id': ds, 'operator': 'pytest'}
    payload.update(kwargs)
    return client.post('/api/forecasts/ensemble', json=payload)


def test_ensemble_15_scenarios_with_band(client):
    ds = dataset_id(client, 'event2')
    resp = _ensemble(client, ds)
    assert resp.status_code == 201, resp.text
    run = resp.json()
    assert run['kind'] == 'ensemble'
    assert run['ensemble_members'] == 15
    assert len(run['steps']) == 40
    for s in run['steps']:
        assert s['q_lower'] <= s['q_corr'] + 1e-6
        assert s['q_corr'] <= s['q_upper'] + 1e-6

    m = run['metrics']
    assert m['members'] == 15
    assert m['peak_min'] <= m['peak_median'] <= m['peak_max']
    assert 0.0 <= m['p_warn'] <= 1.0
    assert 0.0 <= m['p_guar'] <= 1.0
    assert len(m['scenario_peaks']) == 15
    # event2 集合：S07 超保证、S09 超警戒（一期结论）
    peaks = {x['code']: x for x in m['scenario_peaks']}
    assert peaks['S07']['level'] == '超保证'
    assert peaks['S09']['level'] == '超警戒'


def test_ensemble_subset_scenarios(client):
    ds = dataset_id(client, 'event2')
    resp = _ensemble(client, ds, scenario_codes=['S07', 'S09'])
    assert resp.status_code == 201
    run = resp.json()
    assert run['ensemble_members'] == 2
    assert [x['code'] for x in run['metrics']['scenario_peaks']] == ['S07', 'S09']


def test_ensemble_requires_scenarios(client):
    ds = dataset_id(client, 'event4')
    resp = _ensemble(client, ds)
    assert resp.status_code == 422
    assert '情景' in resp.json()['detail']


def test_scenario_endpoint(client):
    ds2 = dataset_id(client, 'event2')
    ds4 = dataset_id(client, 'event4')
    data = client.get('/api/scenarios', params={'dataset_id': ds2}).json()
    assert data['total'] == 15
    assert data['items'][0]['code'] == 'S01'
    assert client.get('/api/scenarios', params={'dataset_id': ds4}).json()['total'] == 0


def test_ensemble_alert_uses_probability(client):
    ds = dataset_id(client, 'event2')
    run = _ensemble(client, ds).json()
    assert run['metrics']['p_warn'] == 0.8
    assert run['metrics']['p_guar'] == 0.5333
    alert = client.get('/api/alerts').json()['items'][0]
    assert alert['level'] == '超保证'
    assert '超保证概率' in alert['message']
    assert alert['p_guar'] == 0.5333
