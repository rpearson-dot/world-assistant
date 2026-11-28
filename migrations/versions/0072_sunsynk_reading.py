"""Sunsynk / Deye inverter readings (solar, grid, battery, house load), every five minutes.

Revision ID: 0072
Revises: 0071
Create Date: 2026-11-28
"""

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE sunsynk_reading (
          inverter text NOT NULL,
          at timestamptz NOT NULL DEFAULT now(),
          pv_w double precision, grid_w double precision, battery_w double precision, load_w double precision,
          inverter_w double precision, soc double precision, battery_v double precision, battery_temp_c double precision,
          pv_today_kwh double precision, load_today_kwh double precision,
          grid_import_today_kwh double precision, grid_export_today_kwh double precision,
          battery_charge_today_kwh double precision, battery_discharge_today_kwh double precision,
          grid_hz double precision,
          PRIMARY KEY (inverter, at)
        )""")
    op.execute("""
        CREATE TABLE sunsynk_config (
          inverter text PRIMARY KEY,
          at timestamptz NOT NULL DEFAULT now(),
          settings jsonb NOT NULL
        )""")
    op.execute("""
        CREATE TABLE sunsynk_write (
          id bigserial PRIMARY KEY,
          at timestamptz NOT NULL DEFAULT now(),
          inverter text NOT NULL,
          who text NOT NULL,
          change jsonb NOT NULL,
          outcome text NOT NULL,
          applied boolean
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sunsynk_write")
    op.execute("DROP TABLE IF EXISTS sunsynk_config")
    op.execute("DROP TABLE IF EXISTS sunsynk_reading")
