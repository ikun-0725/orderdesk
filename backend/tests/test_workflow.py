"""在隔离的 PostgreSQL 测试库中验证业务流程。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import extract, main, worker, workflow
from app.db import Event, Order, Request, Session, engine, now, today
from app.schemas import Extraction, Intake, Rebase, Review
from app.seed import seed

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def sandbox():
    if engine.url.database != 'orderdesk_test' or engine.url.host != 'testdb':
        pytest.fail('Only run tests with compose.test.yaml')
    with engine.begin() as conn:
        conn.execute(text('TRUNCATE events, requests, orders RESTART IDENTITY'))
    seed()


def incoming(source='mail-01', body='折光台灯从 80 盏改为 100 盏。'):
    return Intake(
        source_id=source, subject='下周调整', sender='小李', body=body, order_code='PO-2612-048'
    )


def queue(**kwargs):
    with Session.begin() as db:
        return workflow.enqueue(db, incoming(**kwargs), 'test')['id']


def take(uid):
    with Session() as db:
        return db.get(Request, uid)


def command(qty=90, version=1, **kwargs):
    args = dict(
        action='approve',
        version=version,
        attempt=1,
        due=today() + timedelta(days=15),
        quantities={'LT-042': qty, 'PD-116': 32, 'WL-008': 60, 'FL-201': 18},
        acknowledge=True,
    )
    return Review(**{**args, **kwargs})


def submit(uid, data):
    return client.post(f'/api/requests/{uid}/decision', json=data.model_dump(mode='json'))


def parallel(*funcs):
    barrier = Barrier(len(funcs))

    def execute(fn):
        barrier.wait(timeout=5)
        return fn()

    with ThreadPoolExecutor(len(funcs)) as pool:
        return list(pool.map(execute, funcs))


def test_seed_idempotent_and_inbox_search():
    seed()
    inbox = client.get('/api/requests?group=pending').json()
    assert len(inbox['items']) == 6 and inbox['counts']['manual'] == 2
    assert len(client.get('/api/requests', params={'q': '栖木'}).json()['items']) == 1
    assert not client.get('/api/requests', params={'q': '%'}).json()['items']
    assert len(client.get('/api/orders').json()) == 8


def test_invalid_filter_returns_validation_error():
    response = client.get('/api/requests?group=unknown')
    assert response.status_code == 422
    assert '未知筛选项' in response.json()['detail']


@pytest.mark.parametrize('value', ['', '   '])
def test_blank_body_returns_field_error(value):
    payload = incoming().model_dump() | {'body': value}
    response = client.post('/api/requests', json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body['detail'] == '输入不符合约束，请检查必填项、数量和日期'
    assert body['fields'] == ['body.body']


def test_missing_request_returns_not_found():
    response = client.get('/api/requests/99999')
    assert response.status_code == 404
    assert '记录不存在' in response.json()['detail']


def test_concurrent_inbox_deduplication_and_different_content():
    def deliver():
        with Session.begin() as db:
            return workflow.enqueue(db, incoming(), 'test')

    a, b = parallel(deliver, deliver)
    assert a['id'] == b['id'] and a['duplicate'] != b['duplicate']
    response = client.post('/api/requests', json=incoming(body='另一封').model_dump())
    assert response.status_code == 409


def test_simultaneous_claims_get_distinct_jobs():
    first, second = queue(), queue(source='two')
    assert {job.id for job in parallel(worker.claim, worker.claim)} == {first, second}
    assert worker.claim() is None


def test_expired_attempt_cannot_write_over_new_result():
    uid = queue()
    old = worker.claim()
    with Session.begin() as db:
        db.get(Request, uid).lease_until = now() - timedelta(seconds=1)
    assert not worker.finish(old, error='too late')
    new = worker.claim()
    assert new.attempt == old.attempt + 1
    assert not worker.finish(old, error='late during takeover')
    assert take(uid).state == 'running'
    assert worker.process(new)
    assert not worker.finish(old, error='late')
    req = take(uid)
    assert req.proposal['lines'][0]['qty'] == 100 and req.state == 'review'
    assert submit(uid, command()).status_code == 409
    assert submit(uid, command(attempt=2)).status_code == 200


def test_atomic_approval_and_idempotent_replay():
    forged = command().model_dump(mode='json')
    forged['actor'] = '伪造的审核员'
    response = client.post('/api/requests/1/decision', json=forged)
    assert response.status_code == 422 and response.json()['fields'] == ['body.actor']
    assert take(1).decision is None

    first, second = parallel(lambda: submit(1, command()), lambda: submit(1, command()))
    assert sorted([first.json()['replayed'], second.json()['replayed']]) == [False, True]
    assert submit(1, command(99)).status_code == 409
    assert submit(1, command(note='更改备注')).status_code == 409
    r = client.get('/api/requests/1').json()
    assert r['decision']['delta'] == 268000 and r['order']['version'] == 2
    assert r['base']['items'][0]['qty'] == 80 and r['proposal']['lines'][0]['qty'] == 120
    approved = [ev for ev in r['events'] if ev['action'] == 'approved']
    assert len(approved) == 1
    assert r['decision']['actor'] == '林知夏'
    assert r['decision']['actor'] == approved[0]['actor']


def test_parallel_orders_conflict_rebase_and_note():
    uid = queue()
    worker.process(worker.claim())
    results = parallel(lambda: submit(uid, command(91)), lambda: submit(1, command(92)))
    assert sorted(x.status_code for x in results) == [200, 409]
    loser = uid if results[0].status_code == 409 else 1
    assert client.get(f'/api/requests/{loser}').json()['stale']
    with Session.begin() as db:
        workflow.rebase(db, loser, Rebase(version=1, current=2), 'test')
    assert submit(loser, command(98, version=2)).status_code == 422
    assert submit(loser, command(98, version=2, note='电话核对')).status_code == 200
    assert take(loser).decision['after']['version'] == 3


def test_transaction_rolls_back_if_audit_fails(monkeypatch):
    def bad_log(db, *args, **kwargs):
        db.add(Event(request_id=-99, actor='test', action='approved', detail='FK must fail'))

    before = client.get('/api/requests/1').json()
    monkeypatch.setattr(workflow, 'record', bad_log)
    with pytest.raises(IntegrityError), Session.begin() as db:
        workflow.decide(db, 1, command(), 'test')
    assert client.get('/api/requests/1').json() == before


def test_reject_is_terminal_and_order_unchanged():
    assert submit(1, command(action='reject')).status_code == 422
    assert submit(1, command(action='reject', note='不符合要求')).status_code == 200
    assert submit(1, command()).status_code == 409
    with Session() as db:
        assert db.get(Order, 'PO-2612-048').version == 1


@pytest.mark.parametrize(
    'changes',
    [
        {'acknowledge': False},
        {'due': today() - timedelta(days=1)},
        {'qty': 80},
        {'quantities': {'invalid': 90}},
        {'quantities': {k: 0 for k in command().quantities}},
    ],
)
def test_invariants(changes):
    assert submit(1, command(**changes)).status_code == 422
    assert take(1).state == 'review'


def test_read_only_and_account_mode(monkeypatch):
    assert (
        client.post(
            '/api/requests', json=incoming().model_dump(), headers={'X-Demo-Role': 'viewer'}
        ).status_code
        == 403
    )
    monkeypatch.setattr(main, 'DEMO', False)
    monkeypatch.setenv('VIEW_PASSWORD', 'test-reader')
    monkeypatch.setenv('REVIEW_PASSWORD', 'test-writer')
    assert client.get('/api/me').status_code == 401
    assert (
        client.post(
            '/api/requests', json=incoming().model_dump(), auth=('viewer', 'test-reader')
        ).status_code
        == 403
    )
    assert (
        client.post(
            '/api/requests', json=incoming().model_dump(), auth=('reviewer', 'test-writer')
        ).status_code
        == 200
    )


@pytest.mark.parametrize('invalid', [True, '120', -4, 100000, 1.5, None])
def test_pydantic_strict_numeric(invalid):
    with pytest.raises(ValidationError):
        Extraction(
            lines=[{'qty': invalid, 'sku': 'LT-042', 'quote': 'test'}],
            delivery=None,
            uncertainty=None,
        )


def test_fake_model_evidence_duplicate_and_missing_keys():
    body = 'PO-2612-049 折光台灯改为 120 盏。请取消浮岛吊灯。'
    lines = [
        ('LT-042', 1200, body),
        ('PD-116', 0, body),
        ('PD-116', 0, body),
        ('XX-000', 1, body),
        ('WL-008', 1, '半月壁灯改为1盏'),
    ]
    raw = Extraction(
        lines=[{'sku': k, 'qty': q, 'quote': s} for k, q, s in lines],
        delivery=None,
        uncertainty=None,
    )
    result = extract.assess(raw, body, take(1).base, 'PO-2612-048')
    assert not result['lines'] and len(result['warnings']) >= 5
    assert result['raw'] == raw.model_dump(mode='json')
    assert any('其他订单号' in w for w in result['warnings'])
    assert any('XX-000' in w for w in result['warnings'])
    assert any('PD-116' in w and '多条' in w for w in result['warnings'])


def test_remote_adapter_request_and_parse(monkeypatch):
    monkeypatch.setenv('MODEL_MODE', 'remote')
    monkeypatch.setenv('MODEL_URL', 'https://model.invalid/chat/completions')
    monkeypatch.setenv('MODEL_ID', 'fixture')
    monkeypatch.setenv('MODEL_KEY', 'test')

    def stub(url, headers, timeout, json):
        assert json['response_format']['json_schema']['strict']
        assert 'price' not in json['messages'][1]['content']
        content = '{"lines":[{"sku":"LT-042","qty":100,"quote":"折光台灯从 80 盏改为 100 盏"}],"delivery":null,"uncertainty":null}'
        return httpx.Response(
            200,
            request=httpx.Request('POST', url),
            json={'choices': [{'message': {'content': content}}]},
        )

    monkeypatch.setattr(extract.httpx, 'post', stub)
    uid = queue()
    assert worker.process(worker.claim())
    assert take(uid).state == 'review' and take(uid).proposal['engine'] == 'fixture'


def test_transient_timeout_budget_manual_retry_and_late_rejection(monkeypatch):
    uid = queue()

    def timeout(*args):
        raise httpx.ReadTimeout('simulated timeout')

    monkeypatch.setenv('MODEL_MODE', 'remote')
    monkeypatch.setattr(extract, 'remote', timeout)
    for i in range(3):
        with Session.begin() as db:
            db.get(Request, uid).available = now() - timedelta(seconds=1)
        worker.process(worker.claim())
        assert take(uid).state == ('manual' if i == 2 else 'queued')
    assert client.post(f'/api/requests/{uid}/retry').status_code == 200
    assert client.post(f'/api/requests/{uid}/retry').status_code == 409
    monkeypatch.setenv('MODEL_MODE', 'offline')
    worker.process(worker.claim())
    assert take(uid).state == 'review' and take(uid).attempt == 4


def test_bad_remote_result_quarantined(monkeypatch):
    uid = queue()
    monkeypatch.setenv('MODEL_MODE', 'remote')

    def broken(*args):
        raise ValueError('not valid JSON')

    monkeypatch.setattr(extract, 'remote', broken)
    worker.process(worker.claim())
    assert take(uid).state == 'manual' and take(uid).decision is None


def test_partial_cancel_reaches_manual_review_without_zeroing_the_order():
    uid = queue(body='请取消折光台灯中的10盏。')
    assert worker.process(worker.claim())
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['state'] == 'manual' and detail['proposal']['lines'] == []
    assert detail['order'] == detail['base'] and detail['decision'] is None


def test_cancel_limit_requires_verification_before_approval():
    uid = queue(body='请取消折光台灯。只取消其中10盏。')
    assert worker.process(worker.claim())
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['state'] == 'manual'
    assert detail['proposal']['lines'] == [] and detail['proposal']['warnings']
    assert detail['proposal']['raw']['lines'][0]['qty'] == 0
    assert detail['order'] == detail['base'] and detail['decision'] is None

    assert next(x for x in detail['order']['items'] if x['sku'] == 'LT-042')['qty'] == 80
    refused = submit(uid, command(70))
    assert refused.status_code == 422 and '核实依据' in refused.json()['detail']
    assert client.get(f'/api/requests/{uid}').json() == detail
    assert submit(uid, command(70, note='客户确认取消10盏，保留70盏')).status_code == 200
    done = client.get(f'/api/requests/{uid}').json()
    assert next(x for x in done['order']['items'] if x['sku'] == 'LT-042')['qty'] == 70
    assert done['order']['version'] == detail['base']['version'] + 1
    assert sum(e['action'] == 'approved' for e in done['events']) == 1


def test_mixed_evidence_requires_manual_review():
    uid = queue(body='折光台灯改为120盏。浮岛吊灯暂缓确认。')
    assert worker.process(worker.claim())
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['state'] == 'manual'
    assert [(line['sku'], line['qty']) for line in detail['proposal']['lines']] == [
        ('LT-042', 120)
    ]
    assert detail['proposal']['warnings']
    assert detail['order'] == detail['base']
    assert detail['decision'] is None

    refused = submit(uid, command(120))
    assert refused.status_code == 422 and '核实依据' in refused.json()['detail']
    unchanged = client.get(f'/api/requests/{uid}').json()
    assert unchanged == detail

    accepted = submit(uid, command(120, note='已电话核实'))
    assert accepted.status_code == 200
    done = client.get(f'/api/requests/{uid}').json()
    assert done['order']['version'] == detail['order']['version'] + 1
    assert next(x for x in done['order']['items'] if x['sku'] == 'LT-042')['qty'] == 120
    assert next(x for x in done['order']['items'] if x['sku'] == 'PD-116')['qty'] == 32
    approvals = [event for event in done['events'] if event['action'] == 'approved']
    assert len(approvals) == 1
    assert approvals[0]['payload']['command']['note'] == '已电话核实'


def test_clear_evidence_enters_review():
    uid = queue(body='折光台灯改为100盏。')
    assert worker.process(worker.claim())
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['state'] == 'review'
    assert [(line['sku'], line['qty']) for line in detail['proposal']['lines']] == [
        ('LT-042', 100)
    ]


@pytest.mark.parametrize('body,original', [
    ('折光台灯改为120盏。实际改为90盏。', 120),
    ('折光台灯改为120盏。数量不变。', 120),
    ('请取消折光台灯。不是全部。', 0),
    ('请取消折光台灯。只退10盏，剩下的照旧。', 0),
])
def test_corrected_quantity_requires_confirmation(body, original):
    uid = queue(body=body)
    assert worker.process(worker.claim())
    req = take(uid)
    assert req.state == 'manual' and req.proposal['warnings']
    assert req.proposal['lines'] == []
    assert req.proposal['raw']['lines'][0]['qty'] == original
    refused = submit(uid, command(90))
    assert refused.status_code == 422 and '核实依据' in refused.json()['detail']
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['order'] == detail['base'] and detail['decision'] is None


def test_delivery_withdrawal_keeps_original_due_on_approval():
    due = today() + timedelta(days=23)
    uid = queue(body=f'折光台灯改为120盏。交期改为{due}。取消交期调整。')
    assert worker.process(worker.claim())
    req = take(uid)
    assert req.state == 'manual' and req.proposal['delivery'] is None
    assert req.proposal['raw']['delivery']['due'] == due.isoformat()
    assert [x['qty'] for x in req.proposal['lines']] == [120]
    assert submit(uid, command(120)).status_code == 422
    data = command(120, note='已核实只改台灯数量，保留原交期')
    assert submit(uid, data).status_code == 200
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['order']['due'] == req.base['due']
    assert detail['order']['version'] == req.base['version'] + 1
    assert next(x for x in detail['order']['items'] if x['sku'] == 'LT-042')['qty'] == 120
    assert sum(e['action'] == 'approved' for e in detail['events']) == 1


@pytest.mark.parametrize('qty', [159, 0])
def test_ordinary_change_and_single_cancellation_need_no_note(qty):
    assert submit(1, command(qty)).status_code == 200
    assert take(1).decision['after']['items'][0]['qty'] == qty


@pytest.mark.parametrize('qty,note', [(160, ''), (161, '  '), (600, '')])
def test_review_uses_final_quantity_and_keeps_one_audit_entry(qty, note):
    before = client.get('/api/requests/1').json()
    assert before['state'] == 'review'
    rejected = submit(1, command(qty, note=note))
    assert rejected.status_code == 422 and '核实依据' in rejected.json()['detail']
    assert client.get('/api/requests/1').json() == before
    data = command(qty, note='客户书面确认')
    assert submit(1, data).json()['replayed'] is False
    assert submit(1, data).json()['replayed'] is True
    detail = client.get('/api/requests/1').json()
    assert detail['order']['version'] == 2
    assert detail['order']['items'][0]['qty'] == qty
    events = [e for e in detail['events'] if e['action'] == 'approved']
    assert len(events) == 1
    assert events[0]['payload']['command']['note'] == '客户书面确认'


def test_any_line_can_require_reason_and_stale_approval_still_conflicts():
    uid = queue()
    worker.process(worker.claim())
    data = command()
    data.quantities['PD-116'] = 64
    assert submit(1, data).status_code == 422
    assert submit(uid, command(95)).status_code == 200
    assert submit(1, data).status_code == 409


def test_order_pages_keep_legacy_shape_and_allow_literal_search():
    orders = client.get('/api/orders').json()
    pages = [client.get(f'/api/orders?page={i}&page_size=3') for i in range(1, 5)]
    assert [len(p.json()) for p in pages] == [3, 3, 2, 0]
    assert all(p.headers['X-Total-Count'] == str(len(orders)) for p in pages)
    assert [row for p in pages for row in p.json()] == orders
    for term in (' po-2612-048 ', '栖木'):
        result = client.get('/api/orders', params={'q': term, 'page': 1})
        assert result.json() == orders[:1] and result.headers['X-Total-Count'] == '1'
    for term in ('%', '_'):
        assert client.get('/api/orders', params={'q': term, 'page': 1}).json() == []
    for query in ('page=0', 'page_size=51', 'page_size=0', 'q=' + '字' * 101):
        assert client.get('/api/orders?' + query).status_code == 422


def test_duplicate_preview_is_scoped_read_only_and_does_not_merge_messages():
    uid = queue()
    path = '/api/requests/duplicates'
    data = incoming(source='new').model_dump()

    def counts():
        with Session() as db:
            return db.execute(
                text('SELECT (SELECT count(*) FROM requests), (SELECT count(*) FROM events)')
            ).one()

    before = counts()
    assert client.post(path, json=data, headers={'X-Demo-Role': 'viewer'}).status_code == 403
    assert client.post(path, json=data).json() == {'id': uid}
    assert client.post(path, json=incoming().model_dump()).json() == {'id': None}
    for key, value in [
        ('order_code', 'PO-2612-047'),
        ('sender', '同事'),
        ('subject', '其他'),
        ('body', '新内容'),
    ]:
        assert client.post(path, json={**data, key: value}).json() == {'id': None}
    assert counts() == before
    assert client.get('/api/requests?q=下周调整').json()['items'][0]['id'] == uid
    result = client.post('/api/requests', json=data).json()
    assert not result['duplicate'] and result['id'] != uid
    assert client.post('/api/requests', json=data).json() == {'id': result['id'], 'duplicate': True}
    assert client.post(path, json={**data, 'source_id': 'third'}).json() == {'id': result['id']}
    assert client.post(path, json=data).json() == {'id': None}
    conflicting = {**data, 'subject': '更正后的主题'}
    assert client.post('/api/requests', json=conflicting).status_code == 409


def test_final_actor_is_part_of_replay_identity():
    data = command()
    with Session.begin() as db:
        workflow.decide(db, 1, data, '审核员甲')
    assert submit(1, data).status_code == 409
    assert take(1).decision['actor'] == '审核员甲'


def test_manual_review_remains_required_after_lowering_quantity():
    uid = queue(body='折光台灯改为160盏。')
    worker.process(worker.claim())
    assert take(uid).state == 'manual'
    assert submit(uid, command(90)).status_code == 422
    assert submit(uid, command(90, note='重新确认')).status_code == 200


def test_rebase_rechecks_threshold_using_new_order_and_cannot_restore_cancelled_line():
    uid = queue(body='折光台灯改为150盏。')
    assert worker.process(worker.claim())
    assert take(uid).state == 'review'
    first = command(75)
    first.quantities['WL-008'] = 0
    assert submit(1, first).status_code == 200
    assert submit(uid, command(150)).status_code == 409
    result = client.post(f'/api/requests/{uid}/rebase', json={'version': 1, 'current': 2})
    assert result.status_code == 200
    updated = take(uid)
    assert updated.base['version'] == 2 and updated.state == 'manual'
    assert any('两倍' in w for w in updated.proposal['warnings'])
    data = command(150, version=2, note='已核实')
    blocked = submit(uid, data)
    assert blocked.status_code == 422 and '不能恢复' in blocked.json()['detail']
    data.quantities['WL-008'] = 0
    assert submit(uid, data).status_code == 200
    assert take(uid).decision['after']['version'] == 3


def test_retry_and_rebase_do_not_restore_an_unsafe_zero():
    uid = queue(body='请取消折光台灯。只取消其中10盏。')
    assert worker.process(worker.claim())
    assert client.post(f'/api/requests/{uid}/retry').status_code == 200
    assert worker.process(worker.claim())
    second = take(uid)
    assert second.attempt == 2 and second.state == 'manual'
    assert second.proposal['lines'] == []
    assert submit(1, command(75)).status_code == 200
    assert submit(uid, command(70, attempt=2, note='原基准')).status_code == 409

    response = client.post(f'/api/requests/{uid}/rebase', json={'version': 1, 'current': 2})
    assert response.status_code == 200
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['state'] == 'manual' and detail['decision'] is None
    assert detail['base'] == detail['order'] and detail['order']['version'] == 2
    assert detail['proposal']['lines'] == [] and detail['proposal']['warnings']
    assert detail['proposal']['raw'] == second.proposal['raw']
    assert sum(e['action'] == 'rebase' for e in detail['events']) == 1


def test_corrected_quantity_stays_blocked_after_retry_and_rebase():
    uid = queue(body='折光台灯改为120盏。实际改为90盏。')
    assert worker.process(worker.claim())
    assert client.post(f'/api/requests/{uid}/retry').status_code == 200
    assert worker.process(worker.claim())
    retried = take(uid)
    assert retried.attempt == 2 and retried.proposal['lines'] == []
    assert submit(1, command(75)).status_code == 200
    response = client.post(f'/api/requests/{uid}/rebase', json={'version': 1, 'current': 2})
    assert response.status_code == 200
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['base'] == detail['order'] and detail['order']['version'] == 2
    assert detail['state'] == 'manual' and detail['decision'] is None
    assert detail['proposal']['lines'] == [] and detail['proposal']['warnings']
    assert detail['proposal']['raw'] == retried.proposal['raw']


def test_withdrawn_delivery_stays_blocked_after_retry_and_rebase():
    withdrawn = today() + timedelta(days=23)
    new_due = today() + timedelta(days=18)
    uid = queue(body=f'折光台灯改为120盏。交期改为{withdrawn}。取消交期调整。')
    assert worker.process(worker.claim())
    assert client.post(f'/api/requests/{uid}/retry').status_code == 200
    assert worker.process(worker.claim())
    second = take(uid)
    assert second.state == 'manual' and second.attempt == 2
    assert second.proposal['delivery'] is None
    assert second.proposal['raw']['delivery']['due'] == withdrawn.isoformat()
    assert [x['qty'] for x in second.proposal['lines']] == [120]

    assert submit(1, command(75, due=new_due)).status_code == 200
    stale = command(120, attempt=2, note='仍在旧基准')
    assert submit(uid, stale).status_code == 409
    response = client.post(f'/api/requests/{uid}/rebase', json={'version': 1, 'current': 2})
    assert response.status_code == 200
    detail = client.get(f'/api/requests/{uid}').json()
    assert detail['base'] == detail['order'] and detail['base']['version'] == 2
    assert detail['base']['due'] == new_due.isoformat()
    assert detail['state'] == 'manual' and detail['decision'] is None
    proposal = detail['proposal']
    assert proposal['delivery'] is None and proposal['warnings']
    assert proposal['raw'] == second.proposal['raw']
    assert [(x['sku'], x['qty']) for x in proposal['lines']] == [('LT-042', 120)]
    assert sum(e['action'] == 'rebase' for e in detail['events']) == 1
