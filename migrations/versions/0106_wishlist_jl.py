"""John Lewis's product index for wishlist suggestions: each product's number and the words of its link, from the
sitemap John Lewis publishes for search engines (app/modules/wishlist/sources/wishlist/jl_index.py).

Revision ID: 0106
Revises: 0105
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0106"
down_revision = "0105"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("wishlist_jl", sa.Column("pid", sa.Text(), primary_key=True), sa.Column("slug", sa.Text(), nullable=False))


def downgrade() -> None:
    op.drop_table("wishlist_jl")
