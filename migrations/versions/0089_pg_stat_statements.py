"""Slow-query statistics: the pg_stat_statements extension, when this Postgres has it and was started with it.

The compose file now starts Postgres with the library loaded. Where it is not (an older compose file, an image
without the contrib extensions), this does nothing and the database page simply shows no statement list.

Revision ID: 0089
Revises: 0088
Create Date: 2026-12-04
"""

from alembic import op

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
        EXCEPTION WHEN OTHERS THEN
            RAISE NOTICE 'pg_stat_statements not available: %', SQLERRM;
        END $$
        """
    )


def downgrade() -> None:
    pass  # harmless to leave; dropping it would lose the history for nothing
