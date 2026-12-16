"""Ratings of how each email or scanned letter was read (the "How it was read" panel on the Inbox and Scans pages): one
thumbs up or down per step (getting the text, the vision model, the reading model), with what did it, so methods and
models can be compared over time. A rating outlives the message it was given for.

Revision ID: 0104
Revises: 0103
Create Date: 2026-12-16
"""

from alembic import op

revision = "0104"
down_revision = "0103"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS inbox_rating (
            id bigserial PRIMARY KEY,
            message_id bigint REFERENCES inbox_message (id) ON DELETE SET NULL,
            step text NOT NULL,
            stage text NOT NULL,
            method text NOT NULL,
            source text NOT NULL,
            score smallint NOT NULL CHECK (score IN (-1, 1)),
            note text,
            rated_by text,
            rated_at timestamptz NOT NULL DEFAULT now()
        )"""
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS inbox_rating_one ON inbox_rating (message_id, step, method) WHERE message_id IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS inbox_rating_method ON inbox_rating (stage, method)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS inbox_rating")
