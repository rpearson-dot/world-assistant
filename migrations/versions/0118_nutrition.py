"""Nutrition (module "nutrition"): the UK's food tables per 100 g, and what each ingredient was said to be.

Revision ID: 0118
Revises: 0117
Create Date: 2026-12-31
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0118"
down_revision = "0117"
branch_labels = None
depends_on = None

NUTRIENTS = ("kcal", "fat", "saturates", "carbs", "sugars", "fibre", "protein", "salt")


def upgrade() -> None:
    op.create_table(
        "nutrition_food",
        sa.Column("code", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("grp", sa.Text(), nullable=False, server_default=""),
        *(sa.Column(n, sa.Float()) for n in NUTRIENTS),  # per 100 g; null: not known
    )
    op.create_table(
        "nutrition_choice",
        sa.Column("name", sa.Text(), primary_key=True),  # the ingredient, as KitchenOwl names it, in lower case
        sa.Column("code", sa.Text()),  # the food it is; kept if the tables are loaded again
        sa.Column("own", JSONB()),  # or its figures per 100 g, from the packet
        sa.Column("leave_out", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("grams_each", sa.Float()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("nutrition_choice")
    op.drop_table("nutrition_food")
