"""M5：输入快照回放与操作留痕。"""
from __future__ import annotations

from conftest import dataset_id, make_run


def test_replay_verifies_snapshot(client):
    ds = dataset_id(client, 'event4')
    run = make_run(client, ds, correction_enabled=True, correction_window=8)

    data = client.get(f"/api/forecasts/{run['id']}/replay").json()
    v = data['verification']
    assert v['verified'] is True
    assert v['hash_match'] is True
    assert v['peak_match'] is True
    assert v['series_hash'] == run['input_hash']
    assert len(data['snapshot']['series']) == 40
    assert data['snapshot']['param_set']['name'] == '一期率定方案'
    assert data['snapshot']['options']['correction_window'] == 8

    actions = {a['action'] for a in data['audit_logs']}
    assert {'dataset.ingest', 'scheme.create', 'scheme.activate',
            'forecast.create'} <= actions
    assert len(data['steps']) == 40


def test_replay_detects_tampered_snapshot(client):
    from db.models import ForecastRun
    from db.session import SessionLocal

    ds = dataset_id(client, 'event4')
    run = make_run(client, ds)

    db = SessionLocal()
    try:
        obj = db.get(ForecastRun, run['id'])
        snap = dict(obj.snapshot)
        snap['series'] = [dict(r) for r in snap['series']]
        snap['series'][0]['p'] = float(snap['series'][0]['p']) + 1.0
        obj.snapshot = snap
        db.commit()
    finally:
        db.close()

    data = client.get(f"/api/forecasts/{run['id']}/replay").json()
    assert data['verification']['hash_match'] is False
    assert data['verification']['verified'] is False


def test_ensemble_replay_lists_member_peaks(client):
    ds = dataset_id(client, 'event2')
    ens = client.post('/api/forecasts/ensemble',
                      json={'dataset_id': ds, 'operator': 'pytest'}).json()
    data = client.get(f"/api/forecasts/{ens['id']}/replay").json()
    assert data['verification']['verified'] is True
    assert len(data['verification']['member_peaks']) == 15


def test_replay_missing_run_404(client):
    assert client.get('/api/forecasts/9999/replay').status_code == 404
