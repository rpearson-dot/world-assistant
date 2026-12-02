"""The World Assistant log: what the modules and the API say when something is wrong.

app_log  a warning, an error or a process event (started, stopping) from the api or the worker: when, which process,
         which module, and the message with its traceback. Kept 30 days. Written by app/applog.py.
job_run  `process` (api or worker, so a restart can mark its own unfinished runs) and `progress` (what a long job says
         it is doing now, shown while it runs).

Revision ID: 0086
Revises: 0085
Create Date: 2026-12-02
"""

from alembic import op

revision = "0086"
down_revision = "0085"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app_log (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          at timestamptz NOT NULL DEFAULT now(),
          level text NOT NULL,
          process text NOT NULL,
          module text NOT NULL,
          logger text NOT NULL,
          message text NOT NULL,
          exc text,
          repeats integer NOT NULL DEFAULT 1
        )""")
    op.execute("CREATE INDEX ix_app_log_at ON app_log (at DESC)")
    op.execute("CREATE INDEX ix_app_log_module ON app_log (module, at DESC)")
    op.execute("ALTER TABLE job_run ADD COLUMN process text, ADD COLUMN progress text")


def downgrade() -> None:
    op.execute("ALTER TABLE job_run DROP COLUMN IF EXISTS progress, DROP COLUMN IF EXISTS process")
    op.execute("DROP TABLE IF EXISTS app_log")
