"""Rooms: whether World Assistant may act on its own in a room (the planner, load shifting, pre-heating) and whether it may
nudge the room's radiator valves. Both are on the Rooms page as "Automation" sliders. Off means nothing is done unprompted;
manual control, alerts and the room recordings carry on.

Revision ID: 0083
Revises: 0082
Create Date: 2026-12-02
"""

from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE room ADD COLUMN automation boolean NOT NULL DEFAULT true, "
        "ADD COLUMN valves_automation boolean NOT NULL DEFAULT false"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE room DROP COLUMN valves_automation, DROP COLUMN automation")
