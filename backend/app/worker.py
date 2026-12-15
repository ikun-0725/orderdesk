import logging
import os
import time
from datetime import timedelta

import httpx
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from . import extract
from .db import Request, Session, now, record

LOG = logging.getLogger('desk.worker')
LEASE_SECONDS = 60
MAX_TRIES = 3


def manual(reason):
    return {'lines': [], 'delivery': None, 'warnings': [reason], 'raw': None}


def claim():
    # 先提交领取租约；查询跳过已锁定任务，供多个处理器并行取件。
    with Session.begin() as db:
        clock = now()
        req = db.scalar(
            select(Request)
            .where(
                or_(
                    (Request.state == 'queued') & (Request.available <= clock),
                    (Request.state == 'running') & (Request.lease_until <= clock),
                )
            )
            .order_by(Request.available, Request.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not req:
            return None
        if req.state == 'running':
            record(db, req, 'expired', '上次提取未在租约内完成')
        if req.retries >= MAX_TRIES:
            req.state, req.lease_until = 'manual', None
            req.proposal = manual('多次提取未完成，已转人工')
            record(db, req, 'manual', '提取次数已用完，转人工处理')
            return None
        req.attempt += 1
        req.retries += 1
        req.state = 'running'
        req.lease_until = clock + timedelta(seconds=LEASE_SECONDS)
        record(db, req, 'running', f'第 {req.attempt} 次领取提取任务')
        return req


def finish(job, proposal=None, error=None, transient=False):
    with Session.begin() as db:
        req = db.get(Request, job.id, with_for_update=True)
        # 只接受当前租约的结果，忽略过期任务或旧提取轮次的迟到响应。
        if (
            not req
            or req.state != 'running'
            or req.attempt != job.attempt
            or req.lease_until <= now()
        ):
            return False
        req.lease_until = None
        if error and transient and req.retries < MAX_TRIES:
            req.state = 'queued'
            delay = 2**req.retries
            req.available = now() + timedelta(seconds=delay)
            record(db, req, 'retry', f'{error}，{delay} 秒后重试')
        else:
            req.proposal = proposal or manual(error or '无可用结果')
            req.state = 'manual' if req.proposal['warnings'] else 'review'
            detail = error or (
                '提取完成，有待核实内容' if req.state == 'manual' else '已生成变更建议'
            )
            record(db, req, req.state, detail, payload=req.proposal)
        return True


def process(job):
    mode = os.getenv('MODEL_MODE', 'offline')
    try:
        items = job.base['items']
        if mode == 'offline':
            result = extract.offline(job.body, items)
        elif mode == 'remote':
            result = extract.remote(job.body, job.order_code, items)
        else:
            raise ValueError('模型运行模式无效')
        proposal = extract.assess(result, job.body, job.base, job.order_code)
        proposal['engine'] = '本地规则' if mode == 'offline' else os.getenv('MODEL_ID')
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        return finish(
            job,
            error=f'提取服务返回 HTTP {status}',
            transient=status in (408, 429) or status >= 500,
        )
    except httpx.TransportError:
        return finish(job, error='提取服务连接异常或超时', transient=True)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, httpx.InvalidURL):
        return finish(job, error='提取配置或返回结构无效，请人工核实')
    return finish(job, proposal)


def run():
    logging.basicConfig(level=logging.INFO)
    LOG.info('提取任务处理器已启动，运行模式=%s', os.getenv('MODEL_MODE', 'offline'))
    while True:
        try:
            job = claim()
            if job:
                accepted = process(job)
                LOG.info(
                    '处理结果：申请=%s，提取轮次=%s，结果已接收=%s', job.id, job.attempt, accepted
                )
            else:
                time.sleep(1)
        except SQLAlchemyError:
            LOG.error('数据库不可用，3 秒后重试')
            time.sleep(3)


if __name__ == '__main__':
    run()
