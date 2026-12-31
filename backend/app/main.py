import os
import secrets
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import func, or_, select, text

from . import workflow as flow
from .db import Event, Order, Request, Session, today
from .schemas import Intake, Rebase, Review

app = FastAPI(
    title='折页 · 采购变更审核',
    version='1.0',
    docs_url='/api/docs',
    openapi_url='/api/openapi.json',
    redoc_url=None,
)
security = HTTPBasic(auto_error=False)
# 演示模式通过请求头切换预置角色，仅供本机体验。
DEMO = os.getenv('DEMO_MODE', 'true').lower() == 'true'


@app.exception_handler(RequestValidationError)
async def bad_payload(request, exc):
    return JSONResponse(
        status_code=422,
        content={
            'detail': '输入不符合约束，请检查必填项、数量和日期',
            'fields': ['.'.join(map(str, e['loc'])) for e in exc.errors()],
        },
    )


def user(
    credentials: Annotated[HTTPBasicCredentials | None, Depends(security)],
    x_demo_role: Annotated[str, Header()] = 'reviewer',
):
    if DEMO:
        role = x_demo_role if x_demo_role in ('reviewer', 'viewer') else 'viewer'
    else:
        passwords = {'reviewer': os.getenv('REVIEW_PASSWORD'), 'viewer': os.getenv('VIEW_PASSWORD')}
        password = credentials and passwords.get(credentials.username)
        if not password or not secrets.compare_digest(
            password.encode(), credentials.password.encode()
        ):
            raise HTTPException(
                401, '请登录', headers={'WWW-Authenticate': 'Basic realm="OrderDesk"'}
            )
        role = credentials.username
    return {
        'name': ('林知夏' if role == 'reviewer' else '周文') if DEMO else role,
        'role': role,
        'demo': DEMO,
        'mode': os.getenv('MODEL_MODE', 'offline'),
        'today': today(),
    }


def reviewer(identity=Depends(user)):
    if identity['role'] != 'reviewer':
        raise HTTPException(403, '当前账号只有查看权限')
    return identity['name']


@app.get('/api/health')
def health():
    with Session() as db:
        db.execute(text('SELECT 1 FROM requests LIMIT 1'))
    return {'ok': True}


@app.get('/api/me')
def me(identity=Depends(user)):
    return identity


def card(req, order):
    return {
        'id': req.id,
        'order_code': order.code,
        'customer': order.customer,
        'subject': req.subject,
        'created': req.created,
        'state': req.state,
        'sender': req.sender,
        'attempt': req.attempt,
        'stale': req.state in flow.PENDING and order.version != req.base['version'],
    }


@app.get('/api/requests')
def inbox(
    q: str = Query('', max_length=100),
    group: str = 'all',
    page: int = Query(1, ge=1),
    _=Depends(user),
):
    with Session() as db:
        stmt = select(Request, Order).join(Order)
        if q.strip():
            stmt = stmt.where(
                or_(
                    *(
                        field.icontains(q.strip(), autoescape=True)
                        for field in (
                            Request.subject,
                            Request.order_code,
                            Request.sender,
                            Order.customer,
                            Request.source_id,
                        )
                    )
                )
            )
        counts = dict(
            db.execute(
                stmt.with_only_columns(
                    Request.state, func.count(), maintain_column_froms=True
                ).group_by(Request.state)
            ).all()
        )
        groups = {
            'pending': flow.PENDING,
            'manual': ('manual',),
            'closed': flow.CLOSED,
            'working': ('queued', 'running'),
        }
        if group in groups:
            stmt = stmt.where(Request.state.in_(groups[group]))
        elif group != 'all':
            raise HTTPException(422, '未知筛选项')
        rows = db.execute(
            stmt.order_by(Request.created.desc(), Request.id.desc())
            .offset((page - 1) * 30)
            .limit(30)
        )
        return {'items': [card(*row) for row in rows], 'counts': counts}


@app.get('/api/requests/{uid}')
def detail(uid: int, _=Depends(user)):
    with Session() as db:
        req, order = flow.require(
            db.execute(select(Request, Order).join(Order).where(Request.id == uid)).first()
        )
        events = db.scalars(select(Event).where(Event.request_id == uid).order_by(Event.id)).all()
        return {
            **card(req, order),
            'source_id': req.source_id,
            'body': req.body,
            'base': req.base,
            'order': order.snapshot(),
            'proposal': req.proposal,
            'decision': req.decision,
            'events': events,
            'email': order.email,
            'contact': order.contact,
        }


@app.post('/api/requests/duplicates')
def duplicate_mail(data: Intake, _=Depends(reviewer)):
    # 仅提示人工核对。同一采购方可以再次发送一封内容相同的新邮件。
    with Session() as db:
        if db.scalar(select(Request.id).where(Request.source_id == data.source_id)):
            # 已用过的编号由正式录入接口返回原申请或编号冲突。
            return {'id': None}
        match = db.scalar(
            select(Request.id)
            .where(
                Request.order_code == data.order_code,
                Request.sender == data.sender,
                Request.subject == data.subject,
                Request.body == data.body,
            )
            .order_by(Request.id.desc())
            .limit(1)
        )
        return {'id': match}


@app.post('/api/requests')
def create(data: Intake, actor=Depends(reviewer)):
    with Session.begin() as db:
        return flow.enqueue(db, data, actor)


@app.post('/api/requests/{uid}/decision')
def review(uid: int, data: Review, actor=Depends(reviewer)):
    with Session.begin() as db:
        return flow.decide(db, uid, data, actor)


@app.post('/api/requests/{uid}/rebase')
def rebase(uid: int, data: Rebase, actor=Depends(reviewer)):
    with Session.begin() as db:
        flow.rebase(db, uid, data, actor)
    return {'id': uid}


@app.post('/api/requests/{uid}/retry')
def retry(uid: int, actor=Depends(reviewer)):
    with Session.begin() as db:
        flow.retry(db, uid, actor)
    return {'id': uid}


@app.get('/api/orders')
def orders(
    response: Response,
    q: str = Query('', max_length=100),
    page: int | None = Query(None, ge=1, le=1000000),
    page_size: int = Query(20, ge=1, le=50),
    _=Depends(user),
):
    with Session() as db:
        stmt = select(Order)
        if term := q.strip():
            stmt = stmt.where(
                or_(
                    Order.code.icontains(term, autoescape=True),
                    Order.customer.icontains(term, autoescape=True),
                )
            )
        if page is not None:
            count = db.scalar(stmt.with_only_columns(func.count(), maintain_column_froms=True))
            response.headers['X-Total-Count'] = str(count)
            stmt = stmt.offset((page - 1) * page_size).limit(page_size)
        return [
            {
                **o.snapshot(),
                'code': o.code,
                'customer': o.customer,
                'contact': o.contact,
                'email': o.email,
            }
            for o in db.scalars(stmt.order_by(Order.code.desc()))
        ]


@app.get('/api/orders/{code}')
def ledger(code: str, _=Depends(user)):
    with Session() as db:
        order = flow.require(db.get(Order, code))
        requests = db.scalars(
            select(Request).where(Request.order_code == code).order_by(Request.created.desc())
        )
        return {
            'order': order,
            'requests': [{**card(r, order), 'decision': r.decision} for r in requests],
        }
