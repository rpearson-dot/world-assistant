"""Greetings cards (module "cards"): each card's design and picture, and the occasions found to offer one for.

Revision ID: 0120
Revises: 0119
Create Date: 2027-01-02
"""

from alembic import op

revision = "0120"
down_revision = "0119"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE card_occasion (
          key text PRIMARY KEY, kind text NOT NULL, what text NOT NULL, name text NOT NULL DEFAULT '', on_date date NOT NULL,
          person_id uuid, source text NOT NULL, state text NOT NULL DEFAULT 'open', seen_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE card (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, title text NOT NULL, occasion text, on_date date, design jsonb NOT NULL,
          picture bytea, printed_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS card")
    op.execute("DROP TABLE IF EXISTS card_occasion")
