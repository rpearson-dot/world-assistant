"""A message handed on to another module (a scan marked as a recipe goes to "recipes"): it leaves the Scans tab and its
pages are kept while it is there.

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0109"
down_revision = "0108"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbox_message", sa.Column("handed_to", sa.Text()))


def downgrade() -> None:
    op.drop_column("inbox_message", "handed_to")
