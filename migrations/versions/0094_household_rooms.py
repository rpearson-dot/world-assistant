"""Home and life: a job can belong to a room (one of Home Assistant's areas, as World Assistant keeps them), and a
room can have its own people, who do that room's jobs unless a job says otherwise.

Revision ID: 0094
Revises: 0093
Create Date: 2026-12-06
"""

from alembic import op

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE household_job ADD COLUMN IF NOT EXISTS room text")
    op.execute("CREATE INDEX IF NOT EXISTS ix_household_job_room ON household_job (room) WHERE room IS NOT NULL")
    op.execute(
        "CREATE TABLE IF NOT EXISTS household_room (area_id text PRIMARY KEY, people text[] NOT NULL DEFAULT '{}', "
        "updated_at timestamptz NOT NULL DEFAULT now())"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS household_room")
    op.execute("DROP INDEX IF EXISTS ix_household_job_room")
    op.execute("ALTER TABLE household_job DROP COLUMN IF EXISTS room")
