"""How many times a recipe's reading was started: one cut off (a restart, or too slow) is read once more, then said to
have failed.

Revision ID: 0117
Revises: 0116
Create Date: 2026-12-31
"""

import sqlalchemy as sa
from alembic import op

revision = "0117"
down_revision = "0116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recipe_draft", sa.Column("tries", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("recipe_draft", "tries")
