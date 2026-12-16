"""Records: the documents filed from the shared inbox (emails, scanned post, pasted files) into the archive (Paperless-ngx),
each with when it comes up for review, and a record of any that were destroyed.

Revision ID: 0103
Revises: 0102
Create Date: 2026-12-16
"""

from alembic import op

revision = "0103"
down_revision = "0102"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS record (
            id bigserial PRIMARY KEY,
            message_id bigint REFERENCES inbox_message (id) ON DELETE SET NULL,
            proposal_id bigint REFERENCES inbox_proposal (id) ON DELETE SET NULL,
            source text NOT NULL,
            title text NOT NULL,
            doc_type text NOT NULL,
            correspondent text,
            doc_date date,
            reference text,
            people jsonb NOT NULL DEFAULT '[]'::jsonb,
            review_on date,
            hold boolean NOT NULL DEFAULT false,
            state text NOT NULL DEFAULT 'filing',
            archive_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            tasks jsonb NOT NULL DEFAULT '[]'::jsonb,
            error text,
            filed_at timestamptz, filed_by uuid,
            reviewed_at timestamptz, reviewed_by uuid,
            destroyed_at timestamptz, destroyed_by uuid,
            created_at timestamptz NOT NULL DEFAULT now())"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_review ON record (state, review_on)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_message ON record (message_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS record")
