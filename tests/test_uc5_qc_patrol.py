"""UC5：数据质量巡检——入库/定时质控、异常告警值班群与确认闭环。"""
from __future__ import annotations

import pandas as pd
from conftest import FIXTURES


def test_bootstrap_qc_alert_for_dirty_dataset(client):
    data = client.get('/api/qc-alerts').json()
    assert data['total'] == 1
    alert = data['items'][0]
    assert alert['dataset_code'] == 'event1_qc_demo'
    assert alert['issues_total'] == 2
    assert alert['by_type'].get('缺测') == 2
    assert alert['flagged_steps'] == 2
    assert alert['source'] == 'ingest'
    assert alert['delivery'] == 'logged'
    assert alert['channel'] == 'console'
    assert alert['acked'] is False
    assert 'event1_qc_demo' in alert['message']
    # 干净数据集不告警
    codes = {a['dataset_code'] for a in data['items']}
    assert 'event2' not in codes and 'event4' not in codes


def test_qc_patrol_run_now_is_idempotent(client):
    before = client.get('/api/qc-alerts').json()['total']
    resp = client.post('/api/system/qc-patrol/run-now')
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body['scanned'] == 3
    assert body['created_count'] == 0       # 同批问题已在入库时告警，不重复打扰
    assert client.get('/api/qc-alerts').json()['total'] == before


def test_qc_alert_ack(client):
    alert = client.get('/api/qc-alerts').json()['items'][0]
    resp = client.post(f"/api/qc-alerts/{alert['id']}/ack", json={'actor': '值班长'})
    assert resp.status_code == 200
    body = resp.json()
    assert body['acked'] is True
    assert body['ack_by'] == '值班长'
    assert client.get('/api/qc-alerts', params={'unacked_only': True}).json()['total'] == 0


def test_new_dirty_upload_triggers_qc_alert(client, tmp_path):
    df = pd.read_csv(FIXTURES / 'events' / 'event4.csv', encoding='utf-8-sig')
    df.loc[3, '实测流量Q(m3/s)'] = -999
    path = tmp_path / 'event4_qc.csv'
    df.to_csv(path, index=False, encoding='utf-8-sig')
    resp = client.post('/api/datasets',
                       files={'file': ('event4_qc.csv', path.read_bytes(), 'text/csv')},
                       data={'code': 'event4_qc_upload', 'name': '质控上传样例'})
    assert resp.status_code == 201, resp.text
    assert resp.json()['qc_summary']['issues_total'] >= 1

    alerts = client.get('/api/qc-alerts', params={'dataset_code': 'event4_qc_upload'}).json()
    assert alerts['total'] == 1
    alert = alerts['items'][0]
    assert alert['dataset_code'] == 'event4_qc_upload'
    assert alert['source'] == 'ingest'
    assert alert['issues_total'] >= 1
    assert alert['by_type'].get('缺测', 0) >= 1

    info = client.get('/api/system/info').json()
    assert info['counts']['qc_alerts'] >= 2
    assert info['counts']['unacked_qc_alerts'] >= 2


def test_qc_patrol_status_endpoint(client):
    status = client.get('/api/system/qc-patrol').json()
    assert status['enabled'] is False       # 测试环境关闭调度器
    assert status['interval_minutes'] == 5
    sched = client.get('/api/system/scheduler').json()
    assert 'qc_patrol' in sched
