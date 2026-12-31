"""The logos of your other apps (app/applogo.py): each app's own, or a picture chosen for it.

Revision ID: 0119
Revises: 0118
Create Date: 2026-12-31
"""

from alembic import op

revision = "0119"
down_revision = "0118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app_logo (
          app_id text PRIMARY KEY, source text NOT NULL DEFAULT '', mime text, data bytea, chosen boolean NOT NULL DEFAULT false,
          changed_at timestamptz NOT NULL DEFAULT now(), tried_at timestamptz NOT NULL DEFAULT now()
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app_logo")
