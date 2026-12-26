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


def candidate(body, qty, sku='LT-042'):
    return Extraction(
        lines=[dict(sku=sku, qty=qty, quote=body.split('。')[0])],
        delivery=None,
        uncertainty=None,
    )


@pytest.mark.parametrize('body,qty', [
    ('折光台灯改为 120 盏。暂缓确认。', 120),
    ('折光台灯改为120盏。折光台灯待确认。', 120),
    ('折光台灯预计改为120盏。', 120),
    ('折光台灯先不改为120盏。', 120),
    ('折光台灯库存120盏。', 120),
    ('请取消折光台灯中的10盏。', 0),
    ('取消折光台灯的变更。', 0),
    ('如果预算不足，请取消折光台灯。', 0),
    ('仅取消其中十盏，请取消折光台灯。', 0),
    ('折光台灯改为120盏，折光台灯再改为130盏。', 130),
])
@pytest.mark.parametrize('source', ['offline', 'candidate'])
def test_only_clear_final_quantities_can_prefill(source, body, qty):
    raw = offline(body, BASE['items']) if source == 'offline' else candidate(body, qty)
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert not result['lines'] and result['warnings']


@pytest.mark.parametrize('body', [
    '折光台灯改为120盏。折光台灯又改为130盏。',
    '折光台灯改为120盏。折光台灯不改了。',
    '折光台灯改为120盏。请勿执行。',
    '如果预算充足就把折光台灯改为120盏。',
])
def test_check_context_even_when_candidate_omits_second_sentence(body):
    for raw in [offline(body, BASE['items']), candidate(body, 120)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert not result['lines'] and result['warnings']


@pytest.mark.parametrize('source', ['offline', 'candidate'])
@pytest.mark.parametrize('body', [
    '请取消折光台灯。只取消其中10盏。',
    '仅取消其中十盏；请取消折光台灯。',
    '请取消LT-042。\n取消部分，余下照常发货。',
    '请取消折光台灯。仅限其中十盏。',
    '请取消折光台灯。仅限10盏。',
    '请取消折光台灯。保留20盏。',
    '请取消折光台灯。其中十盏，其余保留。',
    '请取消折光台灯。只减 10 盏。',
    '请取消折光台灯。只取消其中十盏其余按期交付。',
    '请取消折光台灯。只取消其中10盏、浮岛吊灯改为24盏。',
    '请取消折光台灯。只取消其中10盏，浮岛吊灯改为24盏。',
])
def test_partial_cancel_in_another_sentence_blocks_zero(body, source):
    quote = '请取消LT-042' if 'LT-042' in body else '请取消折光台灯'
    raw = offline(body, BASE['items']) if source == 'offline' else candidate(quote, 0)
    assert any(line.sku == 'LT-042' and line.qty == 0 for line in raw.lines)
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert not any(line['sku'] == 'LT-042' for line in result['lines'])
    assert result['warnings']
    assert result['raw'] == raw.model_dump(mode='json')


def test_cancel_limit_preserves_independent_quantity_and_date():
    due = today() + timedelta(days=8)
    body = f'请取消折光台灯。只取消其中10盏。浮岛吊灯改为24盏。交期改为{due}。'
    raw = offline(body, BASE['items'])
    for value in [raw, raw.model_copy(update={'uncertainty': None})]:
        result = assess(value, body, BASE, 'PO-2612-048')
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('PD-116', 24)]
        assert result['delivery']['due'] == due.isoformat()
        assert result['warnings']


def test_named_partial_cancel_does_not_block_another_full_cancel():
    body = '请取消折光台灯。浮岛吊灯取消其中10盏。'
    for raw in [offline(body, BASE['items']), candidate(body, 0)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 0)]
        assert result['warnings']


def test_unclear_limit_with_two_cancelled_items_does_not_guess():
    body = '请取消折光台灯。请取消浮岛吊灯。仅取消其中10盏。'
    raw = offline(body, BASE['items'])
    assert len(raw.lines) == 2
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert result['lines'] == [] and result['warnings']


@pytest.mark.parametrize('body,expected', [
    ('请取消折光台灯。其余不变。', [('LT-042', 0)]),
    ('请取消折光台灯。请取消浮岛吊灯。', [('LT-042', 0), ('PD-116', 0)]),
    ('请取消折光台灯。浮岛吊灯改为24盏。', [('LT-042', 0), ('PD-116', 24)]),
])
def test_clear_cancellation_with_other_instructions(body, expected):
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [(line['sku'], line['qty']) for line in result['lines']] == expected
    assert not result['warnings']


@pytest.mark.parametrize('suffix', ['浮岛吊灯暂缓确认。', '浮岛吊灯估计改为24盏。'])
def test_pause_for_another_item_preserves_clear_line(suffix):
    body = '折光台灯改为120盏。' + suffix
    for raw in [offline(body, BASE['items']), candidate(body, 120)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 120)]
        assert result['warnings']


@pytest.mark.parametrize('suffix', [
    '实际改为90盏。', '改成 90 盏。', '数量不变。', '按原数量。', '折光台灯按原数量。',
    '数量维持不变。', '更正，数量改为90盏。',
])
def test_quantity_correction_without_reliable_target(suffix):
    due = today() + timedelta(days=8)
    body = f'折光台灯改为120盏。{suffix}交期改为{due}。'
    raw = Extraction(
        lines=candidate(body, 120).lines,
        delivery=dict(due=due, quote=f'交期改为{due}'),
        uncertainty=None,
    )
    for value in [offline(body, BASE['items']), raw]:
        result = assess(value, body, BASE, 'PO-2612-048')
        assert result['lines'] == [] and result['warnings']
        assert result['delivery']['due'] == due.isoformat()
        assert result['raw'] == value.model_dump(mode='json')


@pytest.mark.parametrize('suffix', [
    '不是全部。', '并非全部取消。', '只退10盏，剩下的照旧。', '仅退回十盏。', '只退一部分。',
])
def test_partial_return_limits_only_cancelled_line(suffix):
    body = f'请取消折光台灯。{suffix}浮岛吊灯改为24盏。'
    raw = offline(body, BASE['items'])
    assert [(x.sku, x.qty) for x in raw.lines] == [('LT-042', 0), ('PD-116', 24)]
    for value in [raw, raw.model_copy(update={'uncertainty': None})]:
        result = assess(value, body, BASE, 'PO-2612-048')
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('PD-116', 24)]
        assert result['warnings'] and result['raw'] == value.model_dump(mode='json')


@pytest.mark.parametrize('suffix', ['浮岛吊灯数量不变。', '其余商品数量不变。', '交期不变。'])
def test_independent_quantity_survives_unchanged_field(suffix):
    body = '折光台灯改为120盏。' + suffix
    for raw in [offline(body, BASE['items']), candidate(body, 120)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 120)]


def test_quantity_correction_with_named_subject_only_blocks_that_item():
    body = '折光台灯改为120盏。浮岛吊灯改为24盏。浮岛吊灯，数量不变。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 120)]
    assert result['warnings']


def test_quantity_correction_does_not_guess_between_items():
    body = '折光台灯改为120盏。浮岛吊灯改为24盏。实际改为90盏。'
    for raw in [offline(body, BASE['items']), candidate(body, 120)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert not result['lines'] and result['warnings']


@pytest.mark.parametrize('parts,expected', [
    (['折光台灯改为108盏', '浮岛吊灯改为26盏'], [('LT-042', 108), ('PD-116', 26)]),
    (['PD-116 改为 29 盏', 'LT-042 改成 98 盏'], [('PD-116', 29), ('LT-042', 98)]),
])
@pytest.mark.parametrize('separator', ['，', ', '])
def test_two_distinct_quantity_clauses_keep_their_own_quotes(parts, expected, separator):
    body = separator.join(parts) + '。'
    raw = offline(body, BASE['items'])
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert [(x['sku'], x['qty']) for x in result['lines']] == expected
    assert [x['quote'] for x in result['lines']] == parts
    assert not result['warnings']


@pytest.mark.parametrize('body', [
    '如果预算够，折光台灯改为108盏，浮岛吊灯改为26盏。',
    '折光台灯改为108盏，浮岛吊灯改为26盏吗？',
    '折光台灯改为108盏，LT-042改为26盏。',
    '折光台灯改为108盏，浮岛吊灯单价改为26元。',
    '折光台灯改为108盏，浮岛吊灯改为26盏。请勿执行。',
])
def test_ambiguous_pair_cannot_be_accepted_by_shortening_quote(body):
    for raw in [offline(body, BASE['items']), candidate('折光台灯改为108盏', 108)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert result['lines'] == [] and result['warnings']


def test_quantity_from_another_clause_is_not_evidence():
    body = '折光台灯改为108盏，浮岛吊灯改为26盏。'
    for quote in ('折光台灯改为108盏', '浮岛吊灯改为26盏', body):
        result = assess(candidate(quote, 26), body, BASE, 'PO-2612-048')
        assert not result['lines'] and result['warnings']


def test_later_hold_affects_only_one_clause():
    body = '折光台灯改为108盏，浮岛吊灯改为26盏。折光台灯暂缓。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [(x['sku'], x['qty']) for x in result['lines']] == [('PD-116', 26)]
    assert result['warnings']


def test_missing_second_clause_is_flagged_without_guessing_its_quantity():
    body = '折光台灯改为108盏，浮岛吊灯改为26盏。'
    raw = candidate('折光台灯改为108盏', 108)
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 108)]
    assert any('PD-116' in text and '遗漏' in text for text in result['warnings'])
    assert result['raw'] == raw.model_dump(mode='json')


@pytest.mark.parametrize('suffix', ['只取消其中10盏。', '取消10盏其余按期交付。'])
def test_unassigned_partial_cancel_without_a_clear_cancel_pauses_quantities(suffix):
    due = today() + timedelta(days=5)
    body = f'折光台灯改为108盏，浮岛吊灯改为26盏。交期改为{due}。{suffix}'
    raw = offline(body, BASE['items'])
    assert len(raw.lines) == 2 and raw.delivery
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert result['lines'] == [] and result['warnings']
    assert result['delivery']['due'] == due.isoformat()


@pytest.mark.parametrize('suffix', [
    '取消交期调整。', '请取消交付日期的变更。', '交期调整取消。', '撤回交期调整。',
    '撤销交货日期变更。', '交期按原计划。', '交期调整作废。', '交期不变。', '交期调整请取消。',
])
def test_delivery_withdrawal_preserves_clear_quantity(suffix):
    due = today() + timedelta(days=8)
    body = f'折光台灯改为120盏。交期改为{due}。{suffix}'
    raw = Extraction(
        lines=candidate(body, 120).lines,
        delivery=dict(due=due, quote=f'交期改为{due}'),
        uncertainty=None,
    )
    for value in [offline(body, BASE['items']), raw]:
        result = assess(value, body, BASE, 'PO-2612-048')
        assert result['delivery'] is None and result['warnings']
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 120)]
        assert result['raw'] == value.model_dump(mode='json')


def test_delivery_withdrawal_cannot_mask_full_withdrawal():
    due = today() + timedelta(days=8)
    body = f'折光台灯改为120盏。交期改为{due}。撤回交期调整。上一条作废。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert not result['lines'] and not result['delivery'] and result['warnings']


def test_invalid_calendar_day_does_not_discard_valid_quantity():
    body = '折光台灯改为120盏。交期改为2027-02-30。'
    raw = offline(body, BASE['items'])
    assert raw.delivery is None and raw.uncertainty
    assert assess(raw, body, BASE, 'PO-2612-048')['lines'][0]['qty'] == 120


def test_pause_without_subject_holds_quantity_and_delivery():
    target = today() + timedelta(days=21)
    body = f'折光台灯改为120盏。整单交期改为{target}。暂缓确认。'
    raw = offline(body, BASE['items'])
    assert raw.lines and raw.delivery
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert not result['lines'] and not result['delivery'] and result['warnings']


def test_repeated_or_invalid_date_keeps_independent_quantity():
    due = today() + timedelta(days=22)
    for suffix in ['交期暂缓。', '交期改为2027-02-30。', f'交期改为{due + timedelta(days=2)}。']:
        body = f'折光台灯改为120盏。交期改为{due}。{suffix}'
        raw = candidate(body, 120)
        raw = Extraction(lines=raw.lines, delivery=dict(due=due, quote=f'交期改为{due}'), uncertainty=None)
        for value in [offline(body, BASE['items']), raw]:
            result = assess(value, body, BASE, 'PO-2612-048')
            assert result['delivery'] is None and result['warnings']
            assert [x['qty'] for x in result['lines']] == [120]


def test_quantity_hold_preserves_explicit_date():
    due = today() + timedelta(days=5)
    body = f'折光台灯改为120盏。整单交期改为{due}。折光台灯暂缓。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert not result['lines'] and result['warnings']
    assert result['delivery']['due'] == due.isoformat()


def test_invoice_date_cannot_replace_unchanged_delivery():
    body = f'交期不变，开票日期改为{today() + timedelta(days=20)}。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert not result['delivery'] and result['warnings']


def test_long_sentence_does_not_discard_independent_quantity():
    body = '背景' * 260 + '浮岛吊灯改为8盏。折光台灯改为120盏。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [x['qty'] for x in result['lines']] == [120] and result['warnings']


def test_overflow_does_not_silently_truncate_repeated_items():
    raw = offline('折光台灯改为120盏。' * 31, BASE['items'])
    assert not raw.lines and raw.uncertainty


@pytest.mark.parametrize('body', [
    '折光台灯无需改为120盏。',
    '折光台灯不需要120盏。',
    '折光台灯数量为120盏，保持不变。',
    '原折光台灯数量为120盏。',
    '折光台灯改为120盏。上一条不算。',
    '折光台灯改为120盏。折光台灯暂时不动。',
    '折光台灯改为120盏。折光台灯数量不变。',
])
def test_negative_or_historical_quantity_is_not_an_instruction(body):
    for raw in [offline(body, BASE['items']), candidate(body, 120)]:
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert not result['lines'] and result['warnings']


def test_explicit_order_and_delivery_survive_checks():
    due = today() + timedelta(days=21)
    body = f'折光台灯需要120盏。整单交期改为{due}。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [x['qty'] for x in result['lines']] == [120]
    assert result['delivery']['due'] == due.isoformat()
    assert not result['warnings']


def test_date_without_purpose_in_quote_needs_review():
    due = today() + timedelta(days=21)
    body = f'整单交期改为{due}。'
    raw = Extraction(lines=[], delivery=dict(due=due, quote=str(due)), uncertainty=None)
    result = assess(raw, body, BASE, 'PO-2612-048')
    assert not result['delivery'] and result['warnings']


@pytest.mark.parametrize('unchanged_first', [True, False])
def test_unchanged_date_does_not_block_other_sku(unchanged_first):
    due = today() + timedelta(days=21)
    dates = [f'交期改为{due}。', '交期不变。']
    if unchanged_first:
        dates.reverse()
    body = '折光台灯改为120盏。' + ''.join(dates)
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert not result['delivery'] and result['warnings']
    assert [x['qty'] for x in result['lines']] == [120]


@pytest.mark.parametrize('qty,flag', [(159, False), (160, True), (161, True)])
def test_threshold_keeps_quantity_visible(qty, flag):
    body = f'折光台灯改为{qty}盏。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert result['lines'][0]['qty'] == qty
    assert any('两倍' in w and 'LT-042' in w for w in result['warnings']) is flag


@pytest.mark.parametrize('suffix', ['浮岛吊灯写错了，应该是21盏。', '更正：浮岛吊灯，应该是21盏。'])
def test_named_correction_across_comma_only_holds_its_product(suffix):
    due = today() + timedelta(days=8)
    first = f'折光台灯改为120盏。浮岛吊灯改为24盏。交期改为{due}。'
    for text in (first, first + suffix):
        raw = offline(text, BASE['items'])
        result = assess(raw, first + suffix, BASE, 'PO-2612-048')
        assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 120)]
        assert result['delivery']['due'] == due.isoformat() and result['warnings']
        assert result['raw'] == raw.model_dump(mode='json')


@pytest.mark.parametrize('suffix', ['改口，90盏。', '更正，数量是九十盏。', '更正，应该是90盏。'])
def test_unassigned_correction_does_not_discard_delivery(suffix):
    due = today() + timedelta(days=9)
    first = f'折光台灯改为120盏。交期改为{due}。'
    raw = offline(first, BASE['items'])
    result = assess(raw, first + suffix, BASE, 'PO-2612-048')
    assert result['lines'] == [] and result['warnings']
    assert result['delivery']['due'] == due.isoformat()


def test_unnamed_hold_applies_to_all_fields():
    body = f'折光台灯改为120盏。交期改为{today() + timedelta(days=9)}。暂时别改。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert not result['lines'] and not result['delivery'] and result['warnings']


@pytest.mark.parametrize('wording', ['数量是', '数量为'])
def test_standalone_quantity_is_not_a_correction(wording):
    body = f'折光台灯{wording}120盏。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [x['qty'] for x in result['lines']] == [120] and not result['warnings']


@pytest.mark.parametrize(
    'suffix', ['刚才那句不作数。', '等我确认后再改。', '先等我确认。', '刚才写错了。']
)
def test_late_hold_also_blocks_a_candidate_quoting_only_the_first_sentence(suffix):
    due = today() + timedelta(days=4)
    body = f'折光台灯改为120盏，交期改为{due}。{suffix}'
    for raw in (offline(body, BASE['items']), candidate(body, 120)):
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert not result['lines'] and not result['delivery'] and result['warnings']
        assert result['raw'] == raw.model_dump(mode='json')


@pytest.mark.parametrize('suffix', ['，更正，是90盏。', '，以 90 盏为准。', '。更正：是90盏。'])
def test_correction_cannot_be_hidden_by_a_short_quote(suffix):
    body = '折光台灯改为120盏' + suffix
    for raw in (offline(body, BASE['items']), candidate('折光台灯改为120盏', 120)):
        result = assess(raw, body, BASE, 'PO-2612-048')
        assert result['lines'] == [] and result['warnings']


def test_named_correction_keeps_the_other_product():
    body = '折光台灯改为120盏。浮岛吊灯改为24盏。折光台灯以90盏为准。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [(x['sku'], x['qty']) for x in result['lines']] == [('PD-116', 24)]
    assert result['warnings']


def test_full_cancellation_is_still_supported():
    body = '请取消折光台灯。'
    result = assess(offline(body, BASE['items']), body, BASE, 'PO-2612-048')
    assert [(x['sku'], x['qty']) for x in result['lines']] == [('LT-042', 0)]
    assert not result['warnings']
