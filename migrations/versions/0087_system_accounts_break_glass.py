"""System accounts and the break-glass account.

api_client.system  a client that is a system account (the updater), not something a person made: it can make only the
                   calls listed for it in app/people/system.py, whatever its access says.
break_glass        the one break-glass account: a generated username and a slow hash of its password (never the
                   password), who made it and when it was last used. Its single power is to clear a person's sign-in
                   methods from the home network (app/people/breakglass.py).

Revision ID: 0087
Revises: 0086
Create Date: 2026-12-03
"""

from alembic import op

revision = "0087"
down_revision = "0086"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE api_client ADD COLUMN system boolean NOT NULL DEFAULT false")
    op.execute("""
        CREATE TABLE break_glass (
          id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
          username text NOT NULL,
          password_hash text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          created_by uuid,
          last_used_at timestamptz
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS break_glass")
    op.execute("ALTER TABLE api_client DROP COLUMN IF EXISTS system")
