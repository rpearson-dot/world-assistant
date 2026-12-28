"""Properties (module "properties"): the houses whose post and energy World Assistant looks after (this one and any
other), and which documents in the inbox are each one's.

Revision ID: 0113
Revises: 0112
Create Date: 2026-12-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0113"
down_revision = "0112"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "property",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("address", sa.Text()),
        sa.Column("postcode", sa.Text()),  # as written, e.g. "B1 1AA"
        sa.Column("mpan", sa.Text()),  # the electricity meter's 13-digit core
        sa.Column("mprn", sa.Text()),  # the gas meter's number
        sa.Column("region", sa.Text()),  # the electricity region letter, from the MPAN
        sa.Column("home", sa.Boolean(), nullable=False, server_default=sa.false()),  # this house
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "property_doc",
        sa.Column("message_id", sa.BigInteger(), sa.ForeignKey("inbox_message.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("property_id", sa.BigInteger(), sa.ForeignKey("property.id", ondelete="CASCADE")),  # none: looked at, no match
        sa.Column("how", sa.Text(), nullable=False),  # postcode, meter, you
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("property_doc_property", "property_doc", ["property_id"])


def downgrade() -> None:
    op.drop_table("property_doc")
    op.drop_table("property")
