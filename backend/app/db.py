import os
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, create_engine, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def now():
    return datetime.now(timezone.utc)


def today():
    return now().astimezone(ZoneInfo('Asia/Shanghai')).date()


class Base(DeclarativeBase):
    type_annotation_map = {str: Text}


class Order(Base):
    __tablename__ = 'orders'
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer: Mapped[str]
    contact: Mapped[str]
    email: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)
    due: Mapped[date]
    items: Mapped[list] = mapped_column(JSONB)

    def snapshot(self):
        return {'version': self.version, 'due': self.due.isoformat(), 'items': self.items}


class Request(Base):
    __tablename__ = 'requests'
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(unique=True)
    fingerprint: Mapped[str]
    order_code: Mapped[str] = mapped_column(ForeignKey('orders.code'))
    subject: Mapped[str]
    sender: Mapped[str]
    body: Mapped[str]
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    state: Mapped[str] = mapped_column(default='queued')
    base: Mapped[dict] = mapped_column(JSONB)
    proposal: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    decision: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    attempt: Mapped[int] = mapped_column(default=0)
    retries: Mapped[int] = mapped_column(default=0)
    available: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base):
    __tablename__ = 'events'
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey('requests.id'))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str]
    action: Mapped[str]
    detail: Mapped[str]
    payload: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


def record(db, req, action, detail, actor='系统', payload=None, at=None):
    db.add(
        Event(
            request_id=req.id,
            actor=actor,
            action=action,
            detail=detail,
            payload=payload,
            at=at or now(),
        )
    )


Index('ix_inbox', Request.created.desc(), Request.id.desc())
Index(
    'ix_claim',
    Request.available,
    Request.id,
    postgresql_where=text("state IN ('queued','running')"),
)
Index('ix_order', Request.order_code)
Index('ix_request_events', Event.request_id, Event.id)
Index(
    'uq_terminal',
    Event.request_id,
    unique=True,
    postgresql_where=text("action IN ('approved','rejected')"),
)
