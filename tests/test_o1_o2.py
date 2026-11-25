"""O1 实时校正与 O2 预警推送。"""
from __future__ import annotations

from conftest import dataset_id, make_run


def test_correction_effect_recorded(client):
    ds = dataset_id(client, 'event4')
    base = make_run(client, ds)
    run = make_run(client, ds, correction_enabled=True, correction_window=8)
    corr = run['metrics']['correction']
    assert corr['enabled'] is True
    assert corr['window'] == 8
    assert corr['applied'] == 1
    assert corr['factor'] < 1.0
    delta = corr['effect']['delta']
    assert delta['DC_gain'] > 0
    assert delta['RMSE_reduction_pct'] > 0

    # 校正点本身立即修正，窗口结束后过程线与未校正运行分离
    assert run['steps'][7]['q_corr'] != run['steps'][7]['q_sim']
    diffs = [abs(a['q_corr'] - b['q_sim'])
             for a, b in zip(run['steps'][8:], base['steps'][8:])]
    assert max(diffs) > 0.01


def test_alert_created_and_acked(client):
    ds = dataset_id(client, 'event2')
    run = make_run(client, ds)
    assert run['level'] == '超保证'
    assert run['alert_level'] == '超保证'

    alerts = client.get('/api/alerts').json()
    assert alerts['total'] == 1
    alert = alerts['items'][0]
    assert alert['dataset_code'] == 'event2'
    assert alert['delivery'] == 'logged'
    assert alert['acked'] is False

    acked = client.post(f"/api/alerts/{alert['id']}/ack", json={'actor': '值班员'})
    assert acked.status_code == 200
    assert acked.json()['acked'] is True
    assert acked.json()['ack_by'] == '值班员'
    assert client.get('/api/alerts', params={'unacked_only': True}).json()['total'] == 0


def test_no_alert_below_warning(client):
    ds = dataset_id(client, 'event4')
    run = make_run(client, ds)
    assert run['level'] == '正常'
    assert run['alert_level'] is None
    assert client.get('/api/alerts').json()['total'] == 0
