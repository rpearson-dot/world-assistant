"""Schools across the UK: England's register (Get Information about Schools), Wales', Scotland's and Northern Ireland's
lists, and a cache of Explore Education Statistics answers. id is the URN in England, nation-ref elsewhere (sco-5244439).

Revision ID: 0099
Revises: 0098
Create Date: 2026-12-13
"""

from alembic import op

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS school (
            id text PRIMARY KEY, nation text NOT NULL, ref text NOT NULL, urn integer, name text NOT NULL, kind text, type_group text, status text, phase text,
            low_age integer, high_age integer, gender text, religion text, admissions text, sixth_form text, nursery text,
            language text, capacity integer, pupils integer, fsm_pct real, trust text, trust_code text, la text, la_code text,
            address text, town text, postcode text, website text, phone text, ofsted text, ofsted_date date, ukprn text,
            opened date, closed date, urban_rural text, constituency text, ward text, easting integer, northing integer,
            lat double precision, lon double precision, seen timestamptz)"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_school_point ON school (lat, lon) WHERE lat IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_school_name ON school (lower(name))")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_school_urn ON school (urn) WHERE urn IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_school_nation ON school (nation, seen)")
    op.execute("CREATE TABLE IF NOT EXISTS school_cache (key text PRIMARY KEY, fetched_at timestamptz NOT NULL, body jsonb)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS school_cache")
    op.execute("DROP TABLE IF EXISTS school")
