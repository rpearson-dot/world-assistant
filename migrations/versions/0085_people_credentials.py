"""People, phase 2: how a person proves it is them, and elevated rights.

person_credential  an authenticator app (kind totp: the shared secret, encrypted) or a passkey (the public key only).
person_backup_code one-time codes for when the authenticator is lost (stored hashed).
person_elevation   a stretch of time an admin holds elevated rights (a hash of the browser's cookie, never the cookie).
person_challenge   a one-time challenge for a passkey, kept briefly.
audit_log          `class` (what kind of action: house_critical, secrets or people) and `elevated` (did they hold
                   elevated rights), so the shadow report can say "would have needed elevated rights".

Revision ID: 0085
Revises: 0084
Create Date: 2026-12-02
"""

from alembic import op

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE person_credential (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          person_id uuid NOT NULL REFERENCES person (id) ON DELETE CASCADE,
          kind text NOT NULL CHECK (kind IN ('totp', 'passkey')),
          label text NOT NULL DEFAULT '',
          secret_enc text,
          last_counter bigint,
          credential_id text,
          public_key text,
          sign_count bigint NOT NULL DEFAULT 0,
          rp_id text,
          created_at timestamptz NOT NULL DEFAULT now(),
          confirmed_at timestamptz,
          last_used_at timestamptz,
          disabled_at timestamptz
        )""")
    op.execute("CREATE UNIQUE INDEX ux_credential_passkey ON person_credential (credential_id) WHERE credential_id IS NOT NULL")
    op.execute("CREATE INDEX ix_credential_person ON person_credential (person_id)")
    op.execute("""
        CREATE TABLE person_backup_code (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          person_id uuid NOT NULL REFERENCES person (id) ON DELETE CASCADE,
          code_hash text NOT NULL, used_at timestamptz, created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX ix_backup_person ON person_backup_code (person_id)")
    op.execute("""
        CREATE TABLE person_elevation (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          person_id uuid NOT NULL REFERENCES person (id) ON DELETE CASCADE,
          token_hash text NOT NULL UNIQUE, how text NOT NULL, client text,
          started_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL, ended_at timestamptz
        )""")
    op.execute("""
        CREATE TABLE person_challenge (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          person_id uuid NOT NULL REFERENCES person (id) ON DELETE CASCADE,
          kind text NOT NULL, challenge text NOT NULL, expires_at timestamptz NOT NULL
        )""")
    op.execute("ALTER TABLE audit_log ADD COLUMN class text, ADD COLUMN elevated boolean")


def downgrade() -> None:
    op.execute("ALTER TABLE audit_log DROP COLUMN IF EXISTS elevated, DROP COLUMN IF EXISTS class")
    for t in ("person_challenge", "person_elevation", "person_backup_code", "person_credential"):
        op.execute(f"DROP TABLE IF EXISTS {t}")
