"""The whole-house temperature: running units count less, stale and odd readings are left out, one room is not the house."""

from __future__ import annotations

from app.housetemp import Sample, combine


def test_a_running_unit_counts_less() -> None:
    r = combine([Sample("a", "A", 20.0), Sample("b", "B", 24.0, running=True)])
    assert 20.0 < r["c"] < 22.0 and r["used"][1]["weight"] == 0.4  # nearer the idle unit than the plain mean of 22


def test_stale_missing_and_silly_readings_are_left_out_and_explained() -> None:
    r = combine([Sample("a", "A", 20.0), Sample("b", "B", 21.0), Sample("c", "C", None), Sample("d", "D", 20.5, age_min=120),
                 Sample("e", "E", 80.0)])
    assert r["c"] == 20.5 and {x["name"] for x in r["left_out"]} == {"C", "D", "E"}


def test_one_room_is_not_the_house() -> None:
    r = combine([Sample("a", "A", 20.0)])
    assert r["c"] is None and "at least 2" in r["why"]


def test_an_outlier_among_three_or_more_counts_a_quarter() -> None:
    r = combine([Sample("a", "A", 20.0), Sample("b", "B", 20.4), Sample("c", "C", 20.2), Sample("d", "D", 28.0)])
    assert r["used"][3]["weight"] == 0.25 and r["c"] < 21.5


def test_tagged_sensors_weigh_by_their_weight() -> None:
    r = combine([Sample("a", "A", 18.0, weight=1.0), Sample("b", "B", 22.0, weight=2.0)])
    assert r["c"] == 20.7
