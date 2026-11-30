"""People: who is acting (core, phase 1: identity only, nothing is refused yet).

person     a member of the household: display name, role (admin or user), the sign-in login that identifies them
           (the Tailscale login the sidecar passes on), and when they were disabled. Only the core reads this table.
audit_log  person_id: who made a change, when they could be identified.

Revision ID: 0080
Revises: 0079
Create Date: 2026-11-30
"""

from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE person (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, role text NOT NULL CHECK (role IN ('admin', 'user')),
          login text, created_at timestamptz NOT NULL DEFAULT now(), disabled_at timestamptz
        )""")
    op.execute("CREATE UNIQUE INDEX ux_person_login ON person (lower(login)) WHERE login IS NOT NULL AND disabled_at IS NULL")
    op.execute("ALTER TABLE audit_log ADD COLUMN person_id uuid")


def downgrade() -> None:
    op.execute("ALTER TABLE audit_log DROP COLUMN IF EXISTS person_id")
    op.execute("DROP TABLE IF EXISTS person")
