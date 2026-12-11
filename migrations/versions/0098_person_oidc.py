"""People: each person's link to an outside sign-in service (Pocket ID, on trial). One link per person, and an account
there can be linked to only one person. While on trial nothing is granted by it: the link only shows whether the two
agree (docs/pocket-id.md).

Revision ID: 0098
Revises: 0097
Create Date: 2026-12-11
"""

from alembic import op

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE person_oidc (
          person_id uuid PRIMARY KEY REFERENCES person (id) ON DELETE CASCADE,
          issuer text NOT NULL,
          subject text NOT NULL,
          username text,
          email text,
          groups jsonb NOT NULL DEFAULT '[]'::jsonb,
          linked_at timestamptz NOT NULL DEFAULT now(),
          checked_at timestamptz NOT NULL DEFAULT now(),
          last_result text NOT NULL,
          checks integer NOT NULL DEFAULT 1,
          UNIQUE (issuer, subject)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS person_oidc")
