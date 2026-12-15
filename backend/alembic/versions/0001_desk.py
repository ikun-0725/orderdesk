"""创建订单快照、来信任务和审核记录所需的数据表。"""

from alembic import op

revision = '0001_desk'
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE orders (
        code varchar(40) PRIMARY KEY, customer text NOT NULL, contact text NOT NULL,
        email text NOT NULL, version integer NOT NULL CHECK(version > 0),
        due date NOT NULL, items jsonb NOT NULL CHECK(jsonb_typeof(items) = 'array')
    );
    CREATE TABLE requests (
        id serial PRIMARY KEY, source_id text NOT NULL UNIQUE, fingerprint text NOT NULL,
        order_code varchar(40) NOT NULL REFERENCES orders(code), subject text NOT NULL,
        body text NOT NULL, sender text NOT NULL, created timestamptz NOT NULL DEFAULT now(),
        state text NOT NULL CHECK(state IN ('queued','running','review','manual','approved','rejected')),
        base jsonb NOT NULL, proposal jsonb, decision jsonb,
        attempt integer NOT NULL DEFAULT 0, retries integer NOT NULL DEFAULT 0,
        available timestamptz NOT NULL DEFAULT now(), lease_until timestamptz,
        CHECK ((state = 'running') = (lease_until IS NOT NULL)),
        CHECK ((state IN ('approved','rejected')) = (decision IS NOT NULL))
    );
    CREATE INDEX ix_inbox ON requests (created DESC, id DESC);
    CREATE INDEX ix_claim ON requests (available, id) WHERE state IN ('queued','running');
    CREATE INDEX ix_order ON requests (order_code);
    CREATE TABLE events (
        id serial PRIMARY KEY, request_id integer NOT NULL REFERENCES requests(id),
        at timestamptz NOT NULL DEFAULT now(), actor text NOT NULL,
        action text NOT NULL, detail text NOT NULL, payload jsonb
    );
    CREATE INDEX ix_request_events ON events (request_id, id);
    CREATE UNIQUE INDEX uq_terminal ON events(request_id) WHERE action IN ('approved','rejected');
    """)


def downgrade():
    op.drop_table('events')
    op.drop_table('requests')
    op.drop_table('orders')
