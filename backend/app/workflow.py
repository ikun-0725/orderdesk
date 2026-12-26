"""处理来信和审核命令；数据库事务由调用方开启。"""

import hashlib

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .db import Order, Request, now, record, today
from .extract import assess
from .rules import needs_reason
from .schemas import Extraction, Intake, Review

PENDING = ('review', 'manual')
CLOSED = ('approved', 'rejected')


def require(obj):
    if obj is None:
        raise HTTPException(404, '记录不存在')
    return obj


def enqueue(db, data: Intake, actor):
    order = require(db.get(Order, data.order_code))
    # 相同来信编号只接受相同内容，重试时返回已有申请。
    digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    stmt = insert(Request).values(**data.model_dump(), fingerprint=digest, base=order.snapshot())
    new_id = db.scalar(
        stmt.on_conflict_do_nothing(index_elements=['source_id']).returning(Request.id)
    )
    req = db.scalar(select(Request).where(Request.source_id == data.source_id))
    if req.fingerprint != digest:
        raise HTTPException(409, '来信编号已存在且内容不同，请检查编号')
    if new_id:
        record(db, req, 'created', '收到来信，等待提取', actor, req.base)
    return {'id': req.id, 'duplicate': not bool(new_id)}


def lock_request(db, uid):
    return require(db.get(Request, uid, with_for_update=True, populate_existing=True))


def lock_order(db, req):
    return require(db.get(Order, req.order_code, with_for_update=True, populate_existing=True))


def rebase(db, uid, versions, actor):
    req = lock_request(db, uid)
    order = lock_order(db, req)
    if (
        req.state not in PENDING
        or versions.version != req.base['version']
        or versions.current != order.version
        or versions.version == order.version
    ):
        raise HTTPException(409, '申请或订单状态已变化，请重新加载')
    old = req.base
    req.base = order.snapshot()
    if req.proposal.get('raw'):
        checked = assess(
            Extraction.model_validate(req.proposal['raw']), req.body, req.base, order.code
        )
        req.proposal = {**req.proposal, **checked}
    req.state = 'manual'
    record(
        db,
        req,
        'rebase',
        f'基准从 v{old["version"]} 更新到 v{order.version}，需重新确认',
        actor,
        {'previous': old, 'new': req.base},
    )


def retry(db, uid, actor):
    req = lock_request(db, uid)
    if req.state != 'manual':
        raise HTTPException(409, '只有待核实的申请可以重新提取')
    req.retries, req.available, req.state = 0, now(), 'queued'
    req.proposal = None
    record(db, req, 'retry', '人工发起重新提取', actor)


def cost(snapshot):
    return sum(x['qty'] * x['price'] for x in snapshot['items'])


def decide(db, uid, data: Review, actor):
    req = lock_request(db, uid)
    command = data.model_dump(mode='json')
    if req.state in CLOSED:
        # 网络重试只有在操作者和完整命令都相同时才视为重复提交。
        if req.decision['command'] == command and req.decision['actor'] == actor:
            return {'id': uid, 'replayed': True}
        raise HTTPException(409, '申请已处理，不能重复修改')
    if req.state not in PENDING or req.base['version'] != data.version:
        raise HTTPException(409, '申请状态或基准版本已变化，请重新打开')
    if req.attempt != data.attempt:
        raise HTTPException(409, '提取结果已更新，请重新打开')
    decision = {'command': command, 'actor': actor, 'at': now().isoformat()}
    if data.action == 'reject':
        if not data.note:
            raise HTTPException(422, '请填写驳回原因')
        req.decision, req.state = decision, 'rejected'
        record(db, req, 'rejected', data.note, actor)
        return {'id': uid, 'replayed': False}

    order = lock_order(db, req)
    if order.version != data.version:
        raise HTTPException(409, '订单已被其他申请修改，需重新核对')
    if not data.acknowledge:
        raise HTTPException(422, '请确认已核对原文与最终变更')
    if req.state == 'manual' and not data.note:
        raise HTTPException(422, '请填写核实依据')
    if set(data.quantities) != {x['sku'] for x in order.items} or not data.due:
        raise HTTPException(422, '请提交本单全部行项数量与交期')
    if data.due < today():
        raise HTTPException(422, '交期不能早于今天')
    if not any(data.quantities.values()):
        raise HTTPException(422, '不能取消整单，请保留至少一项商品')
    if any(x['qty'] == 0 and data.quantities[x['sku']] for x in order.items):
        raise HTTPException(422, '已取消的商品不能恢复')
    # 以锁定后的订单和审核员最终提交值为准，不能依赖提取时的警告。
    if not data.note and any(
        needs_reason(x['qty'], data.quantities[x['sku']]) for x in order.items
    ):
        raise HTTPException(422, '数量达到原数量的两倍，请填写核实依据')
    changed = [dict(x, qty=data.quantities[x['sku']]) for x in order.items]
    if changed == order.items and data.due == order.due:
        raise HTTPException(422, '订单内容没有变化')
    # 更新订单和审核事件使用同一事务，由路由层统一提交。
    before = order.snapshot()
    order.items, order.due = changed, data.due
    order.version += 1
    after = order.snapshot()
    decision.update(before=before, after=after, delta=cost(after) - cost(before))
    req.decision, req.state = decision, 'approved'
    record(db, req, 'approved', f'订单已更新至 v{order.version}', actor, decision)
    return {'id': uid, 'replayed': False}
