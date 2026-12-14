"""The shared inbox (Home and life): emails collected from the shared mailbox, what was proposed from each, the sender
rules, and every calendar invitation sent.

Revision ID: 0102
Revises: 0101
Create Date: 2026-12-14
"""

from alembic import op

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS inbox_message (
            id bigserial PRIMARY KEY,
            mailbox text NOT NULL, uidvalidity bigint NOT NULL, uid bigint NOT NULL,
            received_at timestamptz, collected_at timestamptz NOT NULL DEFAULT now(),
            from_addr text, subject text, person_id uuid,
            status text NOT NULL,
            why text,
            orig_from text, orig_name text, orig_date timestamptz, orig_subject text, note text,
            category text,
            body_text text, parts jsonb NOT NULL DEFAULT '[]'::jsonb, links jsonb NOT NULL DEFAULT '[]'::jsonb,
            raw bytea,
            extracted jsonb, model text, read_at timestamptz, error text,
            UNIQUE (mailbox, uidvalidity, uid))"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_inbox_message_status ON inbox_message (status, collected_at)")
    op.execute(
        """CREATE TABLE IF NOT EXISTS inbox_proposal (
            id bigserial PRIMARY KEY,
            message_id bigint NOT NULL REFERENCES inbox_message (id) ON DELETE CASCADE,
            kind text NOT NULL,
            data jsonb NOT NULL,
            people jsonb NOT NULL DEFAULT '[]'::jsonb,
            state text NOT NULL DEFAULT 'proposed',
            source text, via text,
            created_at timestamptz NOT NULL DEFAULT now(),
            decided_at timestamptz, decided_by uuid,
            event_uid text, sequence integer NOT NULL DEFAULT 0,
            replaces bigint)"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_inbox_proposal_state ON inbox_proposal (state, created_at)")
    op.execute(
        """CREATE TABLE IF NOT EXISTS inbox_rule (
            id bigserial PRIMARY KEY,
            match text NOT NULL UNIQUE,
            category text NOT NULL,
            auto boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now())"""
    )
    op.execute(
        """CREATE TABLE IF NOT EXISTS inbox_sent (
            id bigserial PRIMARY KEY,
            proposal_id bigint REFERENCES inbox_proposal (id) ON DELETE SET NULL,
            method text NOT NULL, event_uid text NOT NULL, sequence integer NOT NULL,
            recipients jsonb NOT NULL, ok boolean NOT NULL, error text,
            sent_at timestamptz NOT NULL DEFAULT now())"""
    )


def downgrade() -> None:
    for t in ("inbox_sent", "inbox_rule", "inbox_proposal", "inbox_message"):
        op.execute(f"DROP TABLE IF EXISTS {t}")
