"""M1：数据入库与质控。"""
from __future__ import annotations

import io

import pandas as pd
from conftest import FIXTURES, dataset_id, make_run


def test_seeded_golden_datasets(client):
    data = client.get('/api/datasets').json()
    codes = [d['code'] for d in data['items']]
    assert codes == ['event2', 'event4', 'event1_qc_demo']
    e4 = next(d for d in data['items'] if d['code'] == 'event4')
    assert e4['n_steps'] == 40
    assert e4['qc_summary']['issues_total'] == 0
    assert e4['peak_obs'] == 403.0


def test_qc_flags_missing_and_keeps_raw(client):
    ds = dataset_id(client, 'event1_qc_demo')
    detail = client.get(f'/api/datasets/{ds}', params={'flagged_only': True}).json()
    assert detail['qc_summary']['issues_total'] >= 1
    flags = [f for o in detail['observations'] for f in o['flags']]
    assert any(f['issue'] == '缺测' for f in flags)
    missing = next(f for f in flags if f['issue'] == '缺测')
    assert missing['column'] == 'P_白沙(mm)'
    obs = next(o for o in detail['observations'] if o['flags'])
    assert obs['status'] == 'suspect'
    assert obs['raw']['P_白沙(mm)'] is None          # 原始缺测值保留
    assert obs['p_stations']['白沙'] is not None      # 入库值已插值可算


def test_duplicate_code_conflict(client):
    content = (FIXTURES / 'events' / 'event4.csv').read_bytes()
    resp = client.post('/api/datasets', files={'file': ('event4.csv', content, 'text/csv')})
    assert resp.status_code == 409


def test_upload_clean_copy(client):
    content = (FIXTURES / 'events' / 'event4.csv').read_bytes()
    resp = client.post('/api/datasets',
                       files={'file': ('event4_copy.csv', content, 'text/csv')},
                       data={'code': 'event4-copy', 'name': 'event4 副本'})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body['code'] == 'event4-copy'
    assert body['n_steps'] == 40
    assert body['qc_summary']['issues_total'] == 0
    assert body['initial_state']['WU0'] == 20.0   # 未知场次使用默认初始状态


def test_upload_dirty_csv_flags_negative_and_disorder(client, tmp_path):
    rows = {
        '时间': ['2023-01-01 00:00', '2023-01-01 06:00', '2023-01-01 05:00'],
        'P_青岭(mm)': [0.0, 0.0, 0.0], 'P_石林(mm)': [0.0, 0.0, 0.0],
        'P_溪口(mm)': [0.0, 0.0, 0.0], 'P_龙潭(mm)': [0.0, 0.0, 0.0],
        'P_白沙(mm)': [0.0, 0.0, 0.0], 'P_梅溪(mm)': [0.0, 0.0, 0.0],
        '面雨量P(mm)': [0.0, -5.0, 3.0],
        '蒸发皿EM(mm)': [1.0, 1.0, 1.0],
        '实测流量Q(m3/s)': [5.0, 6.0, 7.0],
    }
    path = tmp_path / 'dirty.csv'
    pd.DataFrame(rows).to_csv(path, index=False, encoding='utf-8-sig')
    resp = client.post('/api/datasets',
                       files={'file': ('dirty.csv', path.read_bytes(), 'text/csv')},
                       data={'code': 'dirty-demo'})
    assert resp.status_code == 201, resp.text
    qc = resp.json()['qc_summary']
    assert qc['by_type']['负值'] >= 1
    assert qc['by_type']['乱序'] >= 1
    assert qc['status']['suspect'] >= 1


def test_upload_missing_column_rejected(client, tmp_path):
    path = tmp_path / 'bad.csv'
    path.write_text('时间,面雨量P(mm)\n2023-01-01 00:00,0\n', encoding='utf-8-sig')
    resp = client.post('/api/datasets',
                       files={'file': ('bad.csv', path.read_bytes(), 'text/csv')})
    assert resp.status_code == 422
    assert '缺少必需列' in resp.json()['detail']


def test_delete_dataset_guard(client):
    ds = dataset_id(client, 'event4')
    make_run(client, ds)
    assert client.delete(f'/api/datasets/{ds}').status_code == 409
    qc_ds = dataset_id(client, 'event1_qc_demo')
    assert client.delete(f'/api/datasets/{qc_ds}').status_code == 200
