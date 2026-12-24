"""A recipe draft's own attachment, or the recipe page it came from: an email can hold several recipes.

Revision ID: 0111
Revises: 0110
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0111"
down_revision = "0110"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recipe_draft", sa.Column("part", sa.Integer()))
    op.add_column("recipe_draft", sa.Column("url", sa.Text()))


def downgrade() -> None:
    op.drop_column("recipe_draft", "url")
    op.drop_column("recipe_draft", "part")
