"""Home and life: the household's recurring jobs, and each time one was done (who and when) or skipped.

Revision ID: 0093
Revises: 0092
Create Date: 2026-12-06
"""

from alembic import op

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS household_job (
            id text PRIMARY KEY, title text NOT NULL, area text NOT NULL DEFAULT 'home', notes text,
            rule jsonb NOT NULL, lead_days integer NOT NULL DEFAULT 2, assignees text[] NOT NULL DEFAULT '{}',
            rotate boolean NOT NULL DEFAULT false, turn integer NOT NULL DEFAULT 0,
            notify text NOT NULL DEFAULT 'due', active boolean NOT NULL DEFAULT true,
            source text, source_key text UNIQUE, link text, ticks_when text,
            created_at timestamptz NOT NULL DEFAULT now(), created_by text)"""
    )
    op.execute(
        """CREATE TABLE IF NOT EXISTS household_done (
            id bigserial PRIMARY KEY, job text NOT NULL REFERENCES household_job (id) ON DELETE CASCADE,
            at timestamptz NOT NULL DEFAULT now(), by_person text, for_due date NOT NULL, note text,
            skipped boolean NOT NULL DEFAULT false)"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_household_done_job_at ON household_done (job, at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS household_done")
    op.execute("DROP TABLE IF EXISTS household_job")
