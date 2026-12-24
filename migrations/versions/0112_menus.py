"""Menus (module "menus"): a meal of several courses for a number of guests, made of KitchenOwl recipes, any of them a
side at a smaller portion, with what each needs to cook it on the day.

Revision ID: 0112
Revises: 0111
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0112"
down_revision = "0111"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "menu",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("on_date", sa.Date()),
        sa.Column("serve_at", sa.Time(), nullable=False, server_default="19:30"),
        sa.Column("guests", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("notes", sa.Text()),
        sa.Column("planned_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "menu_course",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("menu_id", sa.BigInteger(), sa.ForeignKey("menu.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("name", sa.Text()),
        sa.Column("eat_minutes", sa.Integer(), nullable=False, server_default="30"),
    )
    op.create_table(
        "menu_dish",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("menu_course.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("recipe_id", sa.BigInteger(), nullable=False),  # KitchenOwl's
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("yields", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prep_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cook_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("side", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("portion", sa.Float(), nullable=False, server_default="1"),
        sa.Column("ahead", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("oven_c", sa.Integer()),
        sa.Column("items", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.create_index("menu_course_menu", "menu_course", ["menu_id"])
    op.create_index("menu_dish_course", "menu_dish", ["course_id"])


def downgrade() -> None:
    op.drop_table("menu_dish")
    op.drop_table("menu_course")
    op.drop_table("menu")
