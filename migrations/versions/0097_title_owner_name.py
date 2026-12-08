"""Tell me about: land registered to a body by name alone. Some owners in the Land Registry company-ownership file carry no
company number (a body made by Royal Charter or statute, such as the Bank of England), so they can only be found by their
exact registered name: an index on the first owner's name, for those titles only.

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-08
"""

from alembic import op

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_enrich_title_owner_unnumbered ON enrich_title ((upper(owners->0->>'name'))) "
        "WHERE company_no IS NULL OR company_no = ''"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_enrich_title_owner_unnumbered")
