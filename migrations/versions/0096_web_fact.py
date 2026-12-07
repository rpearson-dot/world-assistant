"""Tell me about: what websites have been seen to share (an organisation registrant and its address, an analytics or tag
id), so a website links to the others run by the same people.

Revision ID: 0096
Revises: 0095
Create Date: 2026-12-07
"""

from alembic import op

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE IF NOT EXISTS web_fact (domain text NOT NULL, kind text NOT NULL, value text NOT NULL, "
        "shown text NOT NULL, seen_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (domain, kind, value))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_web_fact_value ON web_fact (kind, value)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS web_fact")
