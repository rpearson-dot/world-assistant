"""The car's hourly energy from the charger's running meter total, as well as from its sessions."""

from datetime import UTC, datetime, timedelta

from app.modules.ocpp import energy as E


def msg(at, wh):
    return {"at": at, "charger": "C1", "payload": {"meterValue": [{"timestamp": at.isoformat(), "sampledValue": [
        {"measurand": "Energy.Active.Import.Register", "value": str(wh), "unit": "Wh"}]}]}}


def test_hours_from_the_meter_total_share_each_step_across_the_hours():
    t = datetime(2026, 12, 1, 1, 30, tzinfo=UTC)
    out = dict(E.register_hours([msg(t, 1000), msg(t + timedelta(minutes=60), 5600)]))  # 4.6 kWh over 01:30 to 02:30
    assert round(out[datetime(2026, 12, 1, 1, tzinfo=UTC)], 2) == 2.3 and round(out[datetime(2026, 12, 1, 2, tzinfo=UTC)], 2) == 2.3


def test_a_meter_that_does_not_move_says_nothing_and_messages_without_energy_are_skipped():
    t = datetime(2026, 12, 1, 1, tzinfo=UTC)
    assert E.register_hours([msg(t, 1000), msg(t + timedelta(minutes=30), 1000)]) == []
    assert E.register_hours([{"at": t, "charger": "C1", "payload": {"meterValue": []}}]) == []
