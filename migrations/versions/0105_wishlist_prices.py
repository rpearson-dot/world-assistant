"""Wishlist prices from shops' own product pages: the highest price and how many shops (for a price-comparison page)
beside each sighting, and one price a day per product, so a new lowest price can be told.

Revision ID: 0105
Revises: 0104
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0105"
down_revision = "0104"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wishlist_seen", sa.Column("high", sa.Numeric(10, 2)))
    op.add_column("wishlist_seen", sa.Column("offers", sa.Integer()))
    op.create_table(
        "wishlist_price",
        sa.Column("item_key", sa.Text(), primary_key=True),
        sa.Column("retailer", sa.Text(), primary_key=True),
        sa.Column("product_id", sa.Text(), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("wishlist_price")
    op.drop_column("wishlist_seen", "offers")
    op.drop_column("wishlist_seen", "high")
