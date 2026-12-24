"""What each message is: post (read for events, things to do and filing, as before), a recipe (handed to the Recipes
page) or something to archive (only filed, kept for good).

Revision ID: 0110
Revises: 0109
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0110"
down_revision = "0109"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbox_message", sa.Column("kind", sa.Text(), nullable=False, server_default="post"))


def downgrade() -> None:
    op.drop_column("inbox_message", "kind")
