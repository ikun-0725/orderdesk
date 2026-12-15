"""初始化可重复加载的灯具采购示例数据。"""

from datetime import timedelta

from sqlalchemy import select, text

from .db import Order, Request, Session, now, record, today
from .extract import assess, offline
from .workflow import cost

CATALOG = [
    ('LT-042', '折光台灯', '雾白 / 8 W', 26800, 'desk'),
    ('PD-116', '浮岛吊灯', '琥珀 / Ø 36 cm', 49000, 'pendant'),
    ('WL-008', '半月壁灯', '黄铜 / 暖白光', 18500, 'wall'),
    ('FL-201', '林间落地灯', '石墨黑 / 1.6 m', 72000, 'floor'),
    ('PD-024', '云朵吊灯', '米白 / Ø 48 cm', 52000, 'cloud'),
    ('LT-071', '方舟阅读灯', '深绿 / 12 W', 32000, 'reader'),
]
CUSTOMERS = [
    ('栖木空间设计', '沈佳宁', 'jianing@qimu.example', [80, 32, 60, 18, 0, 0]),
    ('原野酒店管理', '陈行之', 'chen@yuanye.example', [0, 64, 120, 0, 22, 0]),
    ('陆屿建筑事务所', '赵霖', 'lin@liuyu.example', [40, 0, 26, 0, 0, 55]),
    ('青禾商业照明', '许悦', 'yue@qinghe.example', [0, 0, 32, 26, 18, 0]),
    ('间里联合办公', '罗恒', 'heng@jianli.example', [60, 0, 0, 8, 0, 60]),
    ('南桥软装工作室', '林雨', 'yu@nanqiao.example', [16, 10, 0, 0, 20, 0]),
    ('叙白设计事务所', '周琪', 'qi@xubai.example', [0, 25, 12, 8, 0, 0]),
    ('知见文化书店', '夏朗', 'lang@zhijian.example', [42, 0, 0, 0, 5, 85]),
]


def seed():
    with Session.begin() as db:
        db.execute(text('SELECT pg_advisory_xact_lock(703411)'))
        if db.scalar(select(Order.code).limit(1)):
            return
        target = today() + timedelta(days=24)
        when = target.strftime('%Y年%m月%d日')
        mails = [
            (
                '春熙路门店灯具数量及交期调整',
                f'林工，你好！\n\n春熙路店的陈列方案已经定稿，麻烦帮忙更新一下这批灯具的订单。\n\n折光台灯从 80 盏调整为 120 盏。\n浮岛吊灯改为 24 盏。\n整单交期请推迟至 {when}。\n\n其余两款的数量和规格不变。请确认后回传新版订单，谢谢！\n\n沈佳宁\n栖木空间设计｜采购部',
                8,
            ),
            (
                '客房改造项目补货确认',
                '你好，酒店三楼还要补一批。半月壁灯可能要增加二十盏，实际数量待确认。其余照旧。\n\n陈行之',
                26,
            ),
            (
                '图书室二期 · 取消部分灯具',
                '林工好，\n\n阅览区的照明方案有调整，请取消半月壁灯。方舟阅读灯改为 65 盏。交期不变。\n\n赵霖',
                46,
            ),
            (
                '展厅照明采购单数量修订',
                '林工，展厅面积扩大了。\n\n林间落地灯调整为 32 盏。请确认新金额。\n\n许悦',
                85,
            ),
            ('办公区阅读灯数量调整', '你好，\n\n方舟阅读灯改为 600 盏。请核实交期。\n\n罗恒', 132),
            (
                '样板间软装灯具交期变更',
                f'样板间第二批交货，请将交付日期改为 {when}。\n\n谢谢配合。\n林雨',
                205,
            ),
            ('大堂吊灯数量确认', '根据现场尺寸，浮岛吊灯改为 28 盏。谢谢。\n周琪', 1440),
            ('阅读区台灯规格调整', '请将折光台灯由雾白换成浅灰，数量不变。\n夏朗', 1600),
        ]
        for i, (customer, contact, mail, quantities) in enumerate(CUSTOMERS):
            items = [
                dict(sku=sku, name=name, spec=spec, price=price, shape=shape, qty=qty)
                for (sku, name, spec, price, shape), qty in zip(CATALOG, quantities)
                if qty
            ]
            order = Order(
                code=f'PO-2612-{48 - i:03d}',
                customer=customer,
                contact=contact,
                email=mail,
                version=1,
                due=today() + timedelta(days=15 + i),
                items=items,
            )
            db.add(order)
            db.flush()
            subject, body, minutes = mails[i]
            stamp = now() - timedelta(minutes=minutes)
            raw = offline(body, items)
            proposal = {
                **assess(raw, body, order.snapshot(), order.code),
                'engine': '本地规则 · 示例',
            }
            req = Request(
                order_code=order.code,
                subject=subject,
                sender=f'{contact} <{mail}>',
                body=body,
                created=stamp,
                state='manual' if proposal['warnings'] else 'review',
                source_id=f'sample-{i}',
                fingerprint=f'sample-{i}',
                proposal=proposal,
                base=order.snapshot(),
                attempt=1,
                retries=1,
            )
            db.add(req)
            db.flush()
            record(db, req, 'created', '收到示例来信', '林知夏', req.base, stamp)
            record(
                db,
                req,
                req.state,
                '已核对字段与原文',
                '系统',
                proposal,
                stamp + timedelta(seconds=2),
            )
            if i in (6, 7):
                approved = i == 6
                req.state = 'approved' if approved else 'rejected'
                end = stamp + timedelta(minutes=4)
                note = '已与客户确认数量' if approved else '规格替换请另走选品流程'
                req.decision = {
                    'at': end.isoformat(),
                    'actor': '林知夏',
                    'command': {
                        'note': note,
                        'action': 'approve' if approved else 'reject',
                        'attempt': 1,
                        'version': 1,
                        'acknowledge': approved,
                        'quantities': {},
                        'due': None,
                    },
                }
                if approved:
                    order.items = [
                        {**x, 'qty': 28 if x['sku'] == 'PD-116' else x['qty']} for x in items
                    ]
                    order.version += 1
                    after = order.snapshot()
                    req.decision['command'].update(
                        quantities={x['sku']: x['qty'] for x in order.items}, due=after['due']
                    )
                    req.decision.update(
                        before=req.base, after=after, delta=cost(after) - cost(req.base)
                    )
                record(db, req, req.state, note, '林知夏', req.decision, end)


if __name__ == '__main__':
    seed()
