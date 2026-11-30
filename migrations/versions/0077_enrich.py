"""Enrich: what the public registers say about the organisations behind a place.

enrich_org     a company or charity the module has met (its public register entry, with a position from its postcode)
enrich_link    how an organisation relates to a place, a venue or a business (operates, owns, is registered at)
enrich_change  a dated change in an organisation's register entry (a new controller, a director leaving, a charge)
enrich_title   a title in HM Land Registry's company-ownership data (the file you download; see docs/enrich.md)
enrich_press   a newspaper mention: only the headline, outlet, date and link
enrich_cache   an answer from an outside source, kept so the same question is not asked twice

Revision ID: 0077
Revises: 0076
Create Date: 2026-11-30
"""

from alembic import op

revision = "0077"
down_revision = "0076"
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
        CREATE TABLE enrich_org (
          id text PRIMARY KEY,
          source text NOT NULL,
          ref text NOT NULL,
          name text NOT NULL,
          kind text,
          status text,
          address text,
          postcode text,
          lat double precision,
          lon double precision,
          {GEOG},
          facts jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          first_seen timestamptz NOT NULL DEFAULT now(),
          fetched_at timestamptz NOT NULL DEFAULT now()
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_org_geog ON enrich_org USING GIST (geog)")
    op.execute("CREATE INDEX ix_enrich_org_postcode ON enrich_org (postcode)")
    op.execute(
        """
        CREATE TABLE enrich_link (
          org_id text NOT NULL REFERENCES enrich_org (id) ON DELETE CASCADE,
          subject_kind text NOT NULL,
          subject_id text NOT NULL,
          relation text NOT NULL,
          confidence text NOT NULL,
          seen_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (org_id, subject_kind, subject_id, relation)
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_link_subject ON enrich_link (subject_kind, subject_id)")
    op.execute(
        """
        CREATE TABLE enrich_change (
          id text PRIMARY KEY,
          org_id text NOT NULL REFERENCES enrich_org (id) ON DELETE CASCADE,
          kind text NOT NULL,
          happened_on date,
          summary text NOT NULL,
          source text NOT NULL,
          url text,
          detail jsonb NOT NULL DEFAULT '{}'::jsonb,
          seen_at timestamptz NOT NULL DEFAULT now()
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_change_org ON enrich_change (org_id, happened_on DESC)")
    op.execute("CREATE INDEX ix_enrich_change_when ON enrich_change (happened_on DESC)")
    op.execute(
        f"""
        CREATE TABLE enrich_title (
          title_no text PRIMARY KEY,
          dataset text NOT NULL,
          tenure text,
          address text,
          postcode text,
          pc text,
          owners jsonb NOT NULL DEFAULT '[]'::jsonb,
          company_no text,
          price bigint,
          added_on date,
          lat double precision,
          lon double precision,
          {GEOG}
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_title_pc ON enrich_title (pc)")
    op.execute("CREATE INDEX ix_enrich_title_company ON enrich_title (company_no)")
    op.execute("CREATE INDEX ix_enrich_title_geog ON enrich_title USING GIST (geog)")
    op.execute(
        """
        CREATE TABLE enrich_press (
          id text PRIMARY KEY,
          subject text NOT NULL,
          source text NOT NULL,
          title text NOT NULL,
          outlet text,
          url text NOT NULL,
          published date,
          kind text,
          fetched_at timestamptz NOT NULL DEFAULT now()
        )"""
    )
    op.execute("CREATE INDEX ix_enrich_press_subject ON enrich_press (subject, published DESC)")
    op.execute(
        """
        CREATE TABLE enrich_cache (
          key text PRIMARY KEY,
          body jsonb NOT NULL,
          fetched_at timestamptz NOT NULL DEFAULT now()
        )"""
    )


def downgrade() -> None:
    for t in ("enrich_cache", "enrich_press", "enrich_title", "enrich_change", "enrich_link", "enrich_org"):
        op.execute(f"DROP TABLE IF EXISTS {t}")
