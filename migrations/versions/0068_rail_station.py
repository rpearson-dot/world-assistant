"""National Rail station names, three-letter codes and positions.

National Rail's departure service takes only a three-letter code (SNL), and NaPTAN holds no codes, so a station
named in words could not be looked up. This table maps the name to the code, with a position so that when two
stations share a name the nearer one is preferred.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rail_station",
        sa.Column("crs", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("country", sa.Text()),
        sa.Column("seen", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.create_index("ix_rail_station_name", "rail_station", [sa.text("lower(name)")])


def downgrade() -> None:
    op.drop_table("rail_station")
