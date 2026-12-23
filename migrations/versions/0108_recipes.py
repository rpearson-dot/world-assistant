"""Recipes from scans (module "recipes"): the books recipes come from (their measures, UK by default), and each recipe
read from a scanned document, kept as a draft to check and change before it is sent to KitchenOwl.

Revision ID: 0108
Revises: 0107
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0108"
down_revision = "0107"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recipe_book",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("author", sa.Text()),
        sa.Column("publisher", sa.Text()),
        sa.Column("year", sa.Integer()),
        sa.Column("isbn", sa.Text()),
        sa.Column("measures", sa.Text(), nullable=False, server_default="uk"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "recipe_draft",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("message_id", sa.BigInteger(), sa.ForeignKey("inbox_message.id", ondelete="SET NULL")),
        sa.Column("state", sa.Text(), nullable=False, server_default="queued"),  # queued, reading, draft, sent, failed
        sa.Column("handwritten", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("book_id", sa.BigInteger(), sa.ForeignKey("recipe_book.id", ondelete="SET NULL")),
        sa.Column("pages", sa.Text()),
        sa.Column("recipe", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("read", JSONB()),  # what the model read, as it read it
        sa.Column("error", sa.Text()),
        sa.Column("kitchenowl_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
    )
    op.create_index("recipe_draft_state", "recipe_draft", ["state"])


def downgrade() -> None:
    op.drop_table("recipe_draft")
    op.drop_table("recipe_book")
