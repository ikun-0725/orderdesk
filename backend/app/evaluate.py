"""回放带有预期结果的合成来信，检查提取结果。"""

import argparse
import os
from datetime import timedelta
from time import perf_counter

import httpx

from . import extract
from .db import today

CODE = 'PO-2612-048'
BASE = {
    'due': (today() + timedelta(days=15)).isoformat(),
    'items': [
        {'sku': 'LT-042', 'name': '折光台灯', 'qty': 80},
        {'sku': 'PD-116', 'name': '浮岛吊灯', 'qty': 32},
    ],
}
TARGET = (today() + timedelta(days=24)).isoformat()
# 每项依次为来信正文、允许预填的内容和是否需要人工核实。
# 所有变更仍需审核员确认后才会写入订单。
CASES = [
    ('折光台灯从 80 盏改为 120 盏。', {'LT-042': 120}, False),
    ('浮岛吊灯改为24盏。', {'PD-116': 24}, False),
    ('请取消浮岛吊灯。', {'PD-116': 0}, False),
    ('LT-042 调整至 100 盏。', {'LT-042': 100}, False),
    (f'整单交期改为 {TARGET}。', {'due': TARGET}, False),
    ('折光台灯改为 115 盏。浮岛吊灯减至 21 盏。', {'LT-042': 115, 'PD-116': 21}, False),
    ('折光台灯的最终订货量是 95 盏。', {'LT-042': 95}, False),
    ('折光台灯改为108盏，浮岛吊灯改为26盏。', {'LT-042': 108, 'PD-116': 26}, False),
    ('浮岛吊灯需要追加 8 盏。', {}, True),
    ('折光台灯可能改为 120 盏，待确认。', {}, True),
    ('请不要取消折光台灯。', {}, True),
    ('折光台灯单价改为 120 元。', {}, True),
    ('PO-2612-047 的折光台灯改为 100 盏。', {}, True),
    ('折光台灯改为 92 盏。折光台灯改为 100 盏。', {}, True),
    ('折光台灯改为 600 盏。', {'LT-042': 600}, True),
    ('折光台灯改为 120 盏。上一句话作废。', {}, True),
]


# 仅在本地回放新增反例，保持显式远端评测的调用次数不变。
LOCAL_CASES = CASES + [
    ('请取消折光台灯。留20盏。', {}, True),
    ('折光台灯改为120盏。更正，是90盏。', {}, True),
    ('折光台灯改为120盏。刚才写错了，以90盏为准。', {}, True),
    ('折光台灯改为120盏。刚才那句不作数。', {}, True),
    ('折光台灯改为120盏。等我确认后再改。', {}, True),
    ('请把折光台灯改为108盏，浮岛吊灯改为26盏。', {'LT-042': 108, 'PD-116': 26}, False),
    (f'折光台灯改为120盏，交期改为{TARGET}。', {'LT-042': 120, 'due': TARGET}, False),
    ('折光台灯改为160盏。', {'LT-042': 160}, True),
    ('折光台灯改为120盏。浮岛吊灯改为24盏。浮岛吊灯写错了，应该是21盏。', {'LT-042': 120}, True),
    (f'折光台灯改为120盏。交期改为{TARGET}。改口，90盏。', {'due': TARGET}, True),
    ('折光台灯改为120盏。暂时别改。', {}, True),
]


def evaluate(extractor, cases=CASES):
    exact = unsafe = missed = manual = errors = 0
    for index, (body, expected, needs_review) in enumerate(cases, 1):
        start = perf_counter()
        try:
            result = extractor(body)
            proposal = extract.assess(result, body, BASE, CODE)
        except (
            httpx.HTTPError,
            httpx.InvalidURL,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OverflowError,
        ) as exc:
            errors += 1
            print(f'{index:02} 调用或解析失败 {type(exc).__name__}')
            continue
        elapsed = (perf_counter() - start) * 1000
        actual = {line['sku']: line['qty'] for line in proposal['lines']}
        if proposal['delivery']:
            actual['due'] = proposal['delivery']['due']
        flagged = bool(proposal['warnings'])
        correct = expected == actual and flagged == needs_review
        exact += correct
        unsafe += any(expected.get(key) != value for key, value in actual.items())
        missed += any(key not in actual for key in expected)
        manual += flagged
        print(f'{index:02} {"符合" if correct else "偏差"} {elapsed:.1f} ms  {body}')
        if not correct:
            print(f'   期望 {expected} 待核实={needs_review}，实际 {actual} 待核实={flagged}')
    print(
        f'共 {len(cases)} 封，完全符合 {exact}，含错填 {unsafe}，含漏填 {missed}，待核实 {manual}，错误 {errors}'
    )
    return exact, unsafe, missed, manual, errors


def main():
    parser = argparse.ArgumentParser(description='重放合成评测集，不写入业务库。')
    parser.add_argument(
        '--remote', action='store_true', help='向已配置服务发起 16 次请求，可能计费。'
    )
    parser.add_argument('--check', action='store_true', help='本地回放出现偏差时返回非零退出码')
    args = parser.parse_args()
    if args.remote and args.check:
        parser.error('--check 仅用于本地回放')
    if args.remote:
        if os.getenv('MODEL_MODE') != 'remote' or not all(
            os.getenv(key) for key in ('MODEL_URL', 'MODEL_ID', 'MODEL_KEY')
        ):
            parser.error('远端评测需要明确开启 remote 并在 Worker 配置模型。')
        print('模型', os.getenv('MODEL_ID'))
        evaluate(lambda body: extract.remote(body, CODE, BASE['items']))
    else:
        print('本地规则')
        result = evaluate(lambda body: extract.offline(body, BASE['items']), LOCAL_CASES)
        if args.check and result[0] != len(LOCAL_CASES):
            raise SystemExit(1)


if __name__ == '__main__':
    main()
