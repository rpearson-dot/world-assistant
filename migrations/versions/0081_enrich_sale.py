"""Enrich: HM Land Registry Price Paid Data (what each property sold for).

enrich_sale   one sale: price, date, property type, tenure, address and the position of its postcode. The data holds no
              names of buyers or sellers, and World Assistant joins it to no source of names (see docs/enrich.md).

Revision ID: 0081
Revises: 0080
Create Date: 2026-11-30
"""

from alembic import op

revision = "0081"
down_revision = "0080"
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
        CREATE TABLE enrich_sale (
          tx_id text PRIMARY KEY,
          price bigint NOT NULL,
          sold_on date NOT NULL,
          postcode text,
          pc text,
          ptype text,
          new_build boolean NOT NULL DEFAULT false,
          tenure text,
          address text,
          lat double precision,
          lon double precision,
          {GEOG}
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_sale_pc ON enrich_sale (pc, sold_on DESC)")
    op.execute("CREATE INDEX ix_enrich_sale_ungeocoded ON enrich_sale (pc) WHERE lat IS NULL")
    op.execute("CREATE INDEX ix_enrich_sale_geog ON enrich_sale USING GIST (geog)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS enrich_sale")
