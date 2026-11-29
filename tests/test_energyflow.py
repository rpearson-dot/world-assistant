"""Energy flow: how an hour's energy is shared between sources and targets."""

from __future__ import annotations

import pytest

from app.modules.energyflow import flow


def _sum(
    links: dict[tuple[str, str], float], source: str | None = None, target: str | None = None
) -> float:
    return sum(v for (s, t), v in links.items() if (source in (None, s)) and (target in (None, t)))


def test_solar_serves_the_house_then_the_battery_then_the_grid() -> None:
    links = flow.hour_links({"solar": 5, "load": 2, "battery_charge": 2, "grid_export": 1})
    assert _sum(links, "solar", "house") == pytest.approx(2)
    assert _sum(links, "solar", "battery") == pytest.approx(2)
    assert _sum(links, "solar", "export") == pytest.approx(1)


def test_the_battery_and_grid_serve_what_solar_did_not() -> None:
    links = flow.hour_links({"solar": 1, "load": 4, "battery_discharge": 2, "grid_import": 1})
    assert _sum(links, "solar", "house") == pytest.approx(1)
    assert _sum(links, "battery", "house") == pytest.approx(2)
    assert _sum(links, "grid", "house") == pytest.approx(1)


def test_grid_charges_the_battery_only_with_what_the_house_left() -> None:
    links = flow.hour_links({"load": 1, "grid_import": 4, "battery_charge": 3})
    assert _sum(links, "grid", "house") == pytest.approx(1) and _sum(
        links, "grid", "battery"
    ) == pytest.approx(3)


def test_the_car_and_heat_pump_take_their_share_of_every_source() -> None:
    links = flow.hour_links({"solar": 2, "grid_import": 2, "load": 4, "car": 2, "heat_pump": 1})
    assert _sum(links, None, "car") == pytest.approx(2) and _sum(
        links, None, "heat_pump"
    ) == pytest.approx(1)
    assert _sum(links, None, "house") == pytest.approx(1)
    assert links[("solar", "car")] == pytest.approx(1) and links[("grid", "car")] == pytest.approx(
        1
    )  # half solar, half grid


def test_use_is_worked_out_when_not_measured() -> None:
    links = flow.hour_links(
        {"solar": 3, "grid_import": 1, "grid_export": 0.5, "battery_charge": 0.5}
    )
    assert _sum(links, None, "house") == pytest.approx(3)


def test_the_car_and_pump_cannot_exceed_the_use() -> None:
    links = flow.hour_links({"grid_import": 3, "load": 3, "car": 4, "heat_pump": 2})
    assert _sum(links, None, "car") + _sum(links, None, "heat_pump") == pytest.approx(3)
    assert _sum(links, None, "house") == pytest.approx(0, abs=1e-9)


def test_summary_and_the_sentence() -> None:
    s = flow.summary(
        flow.totals(
            {1: {"solar": 4, "load": 3, "grid_export": 1}, 2: {"grid_import": 2, "load": 2}}
        )
    )
    assert s["sources"]["solar"] == pytest.approx(4) and s["targets"]["export"] == pytest.approx(1)
    text = flow.say(s, 7)
    assert "last 7 days" in text and "solar 4.0 kWh" in text and "75% was used" in text
    assert flow.say(flow.summary({}), 1) == "No energy flow recorded yet."
