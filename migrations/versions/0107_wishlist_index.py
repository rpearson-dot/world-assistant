"""Shops' product lists for wishlist suggestions, from the sitemaps they publish for search engines: each product's
link and its words, by shop (app/modules/wishlist/sources/wishlist/shop_index.py). It replaces the John Lewis-only wishlist_jl, which is
left in place unused (migrations here only add).

Revision ID: 0107
Revises: 0106
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0107"
down_revision = "0106"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wishlist_index",
        sa.Column("shop", sa.Text(), primary_key=True),
        sa.Column("url", sa.Text(), primary_key=True),
        sa.Column("words", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("wishlist_index")
