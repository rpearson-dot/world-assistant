"""People's profiles and schools (core: app/people). A school holds its own calendar (terms, holidays, INSET days),
which the bus route log and Home and life's menu read; a profile says, for each person, the few things that help plan
for them (adult or child, school, lunches, diet). The bus route log's own calendar, if one was saved, becomes the first
school.

Revision ID: 0114
Revises: 0113
Create Date: 2026-12-29
"""

from alembic import op

revision = "0114"
down_revision = "0113"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE household_school (
          id serial PRIMARY KEY, name text NOT NULL, calendar jsonb NOT NULL DEFAULT '{}'::jsonb,
          created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE person_profile (
          person_id uuid PRIMARY KEY REFERENCES person (id) ON DELETE CASCADE,
          kind text CHECK (kind IN ('adult', 'child')),
          born date, school_id int REFERENCES household_school (id) ON DELETE SET NULL,
          lunch text CHECK (lunch IN ('school', 'packed', 'home')),
          diet text, allergies text, notes text,
          updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        INSERT INTO household_school (name, calendar)
        SELECT COALESCE(NULLIF(value->>'school', ''), 'School'), value - 'school'
        FROM app_setting WHERE key = 'buslog.calendar' AND jsonb_typeof(value) = 'object'""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS person_profile")
    op.execute("DROP TABLE IF EXISTS household_school")
