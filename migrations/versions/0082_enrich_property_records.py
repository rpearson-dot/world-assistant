"""Enrich: HM Land Registry registered leases and restrictive covenants.

enrich_lease      one registered lease (a title can hold several) with the address it is registered against: date, term and whether the
                  register limits selling or subletting it. No names: personal data is not in the dataset.
enrich_covenant   one registered title that has a restrictive covenant recorded against it, with an address. The dataset says one
                  exists, not what it restricts.

Both are loaded from the monthly FULL files (replaced in one go) and placed at the position of their postcode.

Revision ID: 0082
Revises: 0081
Create Date: 2026-12-01
"""

from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None

GEOG = (
    "geog geography(Point, 4326) GENERATED ALWAYS AS ("
    "CASE WHEN lat IS NULL OR lon IS NULL THEN NULL "
    "ELSE ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography END) STORED"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE enrich_lease (
          id bigserial PRIMARY KEY,
          title_no text NOT NULL,
          reg_order integer,
          address text,
          pc text,
          uprn text,
          tenure text,
          dated date,
          term text,
          alienation boolean,
          price bigint,
          lat double precision,
          lon double precision,
          {GEOG}
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_lease_title ON enrich_lease (title_no)")
    op.execute("CREATE INDEX ix_enrich_lease_ungeocoded ON enrich_lease (pc) WHERE lat IS NULL")
    op.execute("CREATE INDEX ix_enrich_lease_geog ON enrich_lease USING GIST (geog)")
    op.execute(
        f"""
        CREATE TABLE enrich_covenant (
          id bigserial PRIMARY KEY,
          title_no text NOT NULL,
          address text,
          pc text,
          tenure text,
          lat double precision,
          lon double precision,
          {GEOG}
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_covenant_title ON enrich_covenant (title_no)")
    op.execute("CREATE INDEX ix_enrich_covenant_ungeocoded ON enrich_covenant (pc) WHERE lat IS NULL")
    op.execute("CREATE INDEX ix_enrich_covenant_geog ON enrich_covenant USING GIST (geog)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS enrich_covenant")
    op.execute("DROP TABLE IF EXISTS enrich_lease")
