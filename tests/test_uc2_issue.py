"""UC2：预报产品签发与发布（复核 → 签发 → 生成产品 → 推送并留痕；未签发不可发布）。"""
from __future__ import annotations

from conftest import dataset_id, make_run


def test_run_must_be_issued_before_publish_or_product(client):
    ds = dataset_id(client, 'event4')
    run = make_run(client, ds)
    assert run['issue_status'] == 'pending'
    assert run['product_no'] == ''

    # 未签发：产品不可用、不可发布
    product = client.get(f"/api/forecasts/{run['id']}/product")
    assert product.status_code == 409
    assert '尚未签发' in product.json()['detail']

    pub = client.post(f"/api/forecasts/{run['id']}/publish", json={'actor': '值班长'})
    assert pub.status_code == 409
    assert '尚未签发' in pub.json()['detail']

    # 值班长复核签发
    issued = client.post(f"/api/forecasts/{run['id']}/issue",
                         json={'actor': '值班长', 'note': '复核无误'})
    assert issued.status_code == 200, issued.text
    body = issued.json()
    assert body['issue_status'] == 'issued'
    assert body['issued_by'] == '值班长'
    assert body['issued_at']
    assert body['issue_note'] == '复核无误'
    assert body['product_no'].startswith('QY-')
    assert body['product_no'].endswith(f"{run['id']:04d}")

    # 重复签发被拒绝
    again = client.post(f"/api/forecasts/{run['id']}/issue", json={'actor': '值班长'})
    assert again.status_code == 409

    # 生成产品：结果 + 签发人 + 时间
    prod = client.get(f"/api/forecasts/{run['id']}/product")
    assert prod.status_code == 200
    p = prod.json()
    assert p['product_no'] == body['product_no']
    assert p['issued_by'] == '值班长'
    assert p['issued_at'] == body['issued_at']
    assert p['result']['peak'] == 396.641
    assert p['scheme']['name'] == '一期率定方案'
    assert len(p['steps']) == 40
    assert p['published_at'] is None

    # 发布并留痕
    published = client.post(f"/api/forecasts/{run['id']}/publish", json={'actor': '值班长'})
    assert published.status_code == 200, published.text
    pb = published.json()
    assert pb['issue_status'] == 'published'
    assert pb['published_by'] == '值班长'
    assert pb['published_at']

    # 重复发布被拒绝
    assert client.post(f"/api/forecasts/{run['id']}/publish",
                       json={'actor': '值班长'}).status_code == 409

    logs = client.get('/api/audit-logs',
                      params={'object_type': 'forecast', 'limit': 200}).json()['items']
    actions = [l['action'] for l in logs if l['object_id'] == str(run['id'])]
    assert 'forecast.issue' in actions
    assert 'forecast.publish' in actions
    assert 'forecast.publish.rejected' in actions


def test_alert_published_only_after_issue_and_publish(client):
    ds = dataset_id(client, 'event2')
    run = make_run(client, ds)
    alert = client.get('/api/alerts').json()['items'][0]
    assert alert['level'] == '超保证'
    assert alert['published'] is False
    assert alert['published_at'] is None

    # 未签发时发布被拒，预警仍不对外发布
    assert client.post(f"/api/forecasts/{run['id']}/publish",
                       json={'actor': '值班长'}).status_code == 409
    assert client.get(f"/api/alerts/{alert['id']}").json()['published'] is False

    assert client.post(f"/api/forecasts/{run['id']}/issue",
                       json={'actor': '值班长'}).status_code == 200
    assert client.get(f"/api/alerts/{alert['id']}").json()['published'] is False

    resp = client.post(f"/api/forecasts/{run['id']}/publish", json={'actor': '值班长'})
    assert resp.status_code == 200
    a = client.get(f"/api/alerts/{alert['id']}").json()
    assert a['published'] is True
    assert a['published_at']
    assert a['delivery'] == 'logged'       # 未配置 Webhook：控制台通道
    assert a['channel'] == 'console'
    assert a['acked'] is False


def test_ensemble_product_issue_and_publish(client):
    ds = dataset_id(client, 'event2')
    run = client.post('/api/forecasts/ensemble',
                      json={'dataset_id': ds, 'operator': 'pytest'}).json()
    assert run['issue_status'] == 'pending'
    assert run['kind'] == 'ensemble'

    r1 = client.post(f"/api/forecasts/{run['id']}/issue", json={'actor': '值班长'})
    assert r1.status_code == 200
    r2 = client.post(f"/api/forecasts/{run['id']}/publish", json={'actor': '值班长'})
    assert r2.status_code == 200

    prod = client.get(f"/api/forecasts/{run['id']}/product").json()
    assert prod['kind'] == 'ensemble'
    assert prod['alerts']
    assert prod['alerts'][0]['published'] is True


def test_issue_endpoints_missing_run_404(client):
    assert client.post('/api/forecasts/9999/issue', json={'actor': '值班长'}).status_code == 404
    assert client.post('/api/forecasts/9999/publish', json={'actor': '值班长'}).status_code == 404
    assert client.get('/api/forecasts/9999/product').status_code == 404
