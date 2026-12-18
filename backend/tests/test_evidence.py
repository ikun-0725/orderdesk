"""验证原文引述和提取结果的证据校验。"""

from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.db import today
from app.extract import assess, offline
from app.schemas import Extraction, Review

BASE = {
    'due': '2020-02-20',
    'items': [
        {'sku': 'LT-042', 'name': '折光台灯', 'qty': 80},
        {'sku': 'PD-116', 'name': '浮岛吊灯', 'qty': 32},
    ],
}


@pytest.mark.parametrize(
    'body, quote, qty',
    [
        ('折光台灯改为120盏，浮岛吊灯改为24盏。', '折光台灯改为120盏，浮岛吊灯改为24盏', 24),
        ('折光台灯改为1200盏', '折光台灯改为120', 120),
        ('请不要取消折光台灯。', '取消折光台灯', 0),
        ('折光台灯不取消。', '折光台灯不取消', 0),
        ('取消折光台灯？', '取消折光台灯', 0),
        ('折光台灯改为120盏', '折光台灯改为120盏。', 120),
        ('折光台灯从90盏调整为120盏', '折光台灯从90盏调整为120盏', 90),
        ('折光台灯单价改为120元', '折光台灯单价改为120元', 120),
        ('LT-0420改为120盏', 'LT-0420改为120盏', 120),
    ],
)
def test_do_not_prefill_uncertain_evidence(body, quote, qty):
    data = Extraction(
        lines=[dict(sku='LT-042', qty=qty, quote=quote)], delivery=None, uncertainty=None
    )
    checked = assess(data, body, BASE, 'PO-2612-048')
    assert checked['lines'] == [] and checked['warnings']
    assert checked['raw']['lines'][0]['qty'] == qty


@pytest.mark.parametrize(
    'body, qty',
    [('LT-042 改为 120 盏', 120), ('请取消折光台灯', 0), ('折光台灯从90盏调整为120盏', 120)],
)
def test_explicit_evidence_remains_available(body, qty):
    data = Extraction(
        lines=[dict(sku='LT-042', qty=qty, quote=body)], delivery=None, uncertainty=None
    )
    assert assess(data, body, BASE, 'PO-2612-048')['lines'][0]['qty'] == qty


def test_invoice_date_does_not_suggest_a_delivery_date():
    target = today() + timedelta(days=50)
    body = f'开票时间改为 {target}'
    data = Extraction(lines=[], delivery={'due': target, 'quote': body}, uncertainty=None)
    assert assess(data, body, BASE, 'PO-2612-048')['delivery'] is None


@pytest.mark.parametrize('value', ['true', 'yes', 1])
def test_confirmation_requires_explicit_boolean(value):
    with pytest.raises(ValidationError):
        Review(attempt=1, action='approve', version=1, acknowledge=value)


@pytest.mark.parametrize('phrase', ['增加 20 盏', '再加 20 盏', '追加 20 盏', '减少 20 盏'])
def test_delta_is_not_an_absolute_quantity(phrase):
    body = '折光台灯' + phrase
    data = Extraction(
        lines=[dict(sku='LT-042', qty=20, quote=body)], delivery=None, uncertainty=None
    )
    result = assess(data, body, BASE, 'PO-2612-048')
    assert not result['lines'] and result['warnings']


def test_mismatched_order_never_prefills_even_if_evidence_is_valid():
    quote = '折光台灯改为 120 盏'
    data = Extraction(
        lines=[dict(sku='LT-042', qty=120, quote=quote)], delivery=None, uncertainty=None
    )
    result = assess(data, f'订单PO-2612-047。{quote}。', BASE, 'PO-2612-048')
    assert not result['lines'] and '其他订单号' in result['warnings'][0]
    assert result['raw']['lines'][0]['qty'] == 120


@pytest.mark.parametrize('suffix', ['上一句话作废。', '撤回刚才的更改。', '请以原单为准。'])
def test_later_withdrawal_blocks_both_date_and_quantity(suffix):
    quote = '折光台灯改为 120 盏'
    target = today() + timedelta(days=21)
    delivery = f'交期改为 {target}'
    raw = Extraction(
        lines=[dict(sku='LT-042', qty=120, quote=quote)],
        delivery={'due': target, 'quote': delivery},
        uncertainty=None,
    )
    result = assess(raw, f'{quote}。{delivery}。{suffix}', BASE, 'PO-2612-048')
    assert not result['lines'] and not result['delivery'] and result['warnings']
    assert result['raw']['lines'][0]['qty'] == 120

@pytest.mark.parametrize('source', ['offline', 'model'])
@pytest.mark.parametrize(
    'body',
    [
        '折光台灯不一定改为 120 盏。',
        '折光台灯估计改成 120 盏。',
        '折光台灯暂缓确认，改为 120 盏。',
    ],
)
def test_uncertain_quantity_is_not_prefilled(body, source):
    if source == 'offline':
        raw = offline(body, BASE['items'])
    else:
        raw = Extraction(
            lines=[
                {
                    'sku': 'LT-042',
                    'qty': 120,
                    'quote': body.rstrip('。'),
                }
            ],
            delivery=None,
            uncertainty=None,
        )

    result = assess(raw, body, BASE, 'PO-2612-048')

    assert result['lines'] == []
    assert result['warnings']
    assert result['raw'] == raw.model_dump(mode='json')
    if source == 'offline':
        assert raw.lines == []
        assert raw.uncertainty
    else:
        assert raw.lines[0].qty == 120


@pytest.mark.parametrize('source', ['offline', 'model'])
@pytest.mark.parametrize('body', [
    '请取消折光台灯中的10盏。',
    '取消折光台灯的变更。',
    '如果预算不足，请取消折光台灯。',
    '仅取消其中十盏，请取消折光台灯。',
])
def test_partial_cancel_is_not_prefilled(body, source):
    if source == 'offline':
        raw = offline(body, BASE['items'])
    else:
        raw = Extraction(
            lines=[dict(sku='LT-042', qty=0, quote=body.rstrip('。'))],
            delivery=None,
            uncertainty=None,
        )
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert result['lines'] == []
    assert result['warnings']


@pytest.mark.parametrize('body', [
    '请取消折光台灯。',
    '阅览区的照明方案有调整，请取消折光台灯。',
])
def test_full_cancel_still_prefills_zero(body):
    raw = offline(body, BASE['items'])
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert result['lines'][0]['qty'] == 0
    assert not result['warnings']