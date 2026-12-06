"""When a household job is next due: from when it was last done, or on a schedule that keeps to the calendar."""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.household import rules as R

D = date.fromisoformat


def test_counted_from_when_it_was_last_done() -> None:
    weekly = R.check({"every": 1, "unit": "week"})
    assert R.next_due(weekly, None, D("2026-12-06"), created=D("2026-12-01")) == D("2026-12-01")  # never done: due now
    assert R.next_due(weekly, D("2026-12-04"), D("2026-12-06")) == D("2026-12-11")
    assert R.next_due(R.check({"every": 1, "unit": "month"}), D("2027-01-31"), D("2027-02-01")) == D("2027-02-28")


def test_on_a_schedule_a_missed_one_stays_due_until_done() -> None:
    bins = R.check({"every": 2, "unit": "week", "from": "schedule", "start": "2026-12-01", "weekdays": [1]})  # every other Tuesday
    assert R.next_due(bins, None, D("2026-12-06")) == D("2026-12-01")  # missed: overdue
    assert R.next_due(bins, D("2026-12-01"), D("2026-12-06")) == D("2026-12-15")
    assert R.next_due(bins, D("2026-12-15"), D("2026-12-16")) == D("2026-12-29")
    tax = R.check({"every": 1, "unit": "year", "from": "schedule", "start": "2027-01-31"})
    assert R.next_due(tax, None, D("2026-12-06")) == D("2027-01-31")
    assert R.next_due(tax, D("2027-01-31"), D("2027-01-21")) == D("2028-01-31")  # filed on 20 Jan, covering 31 Jan: next year's
    month_end = R.check({"every": 1, "unit": "month", "from": "schedule", "start": "2026-12-01", "monthday": -1})
    assert R.next_due(month_end, D("2026-12-31"), D("2027-01-02")) == D("2027-01-31")
    assert R.next_due(month_end, D("2027-01-31"), D("2027-02-01")) == D("2027-02-28")
    smoke = R.check({"every": 1, "unit": "month", "from": "schedule", "start": "2026-12-01", "monthday": 1})
    assert R.next_due(smoke, D("2026-12-01"), D("2026-12-02")) == D("2027-01-01")


def test_status_words_and_checks() -> None:
    today = D("2026-12-06")
    assert [R.status(D(x), today, 3) for x in ("2026-12-05", "2026-12-06", "2026-12-09", "2026-12-10")] == ["overdue", "today", "soon", "later"]
    assert R.words(R.check({"every": 2, "unit": "week", "from": "schedule", "start": "2026-12-01", "weekdays": [1, 3]})) == "every 2 weeks on Tue, Thu"
    assert R.words(R.check({"every": 1, "unit": "week"})) == "every week, counted from when it was last done"
    assert R.words(R.check({"every": 1, "unit": "year", "from": "schedule", "start": "2027-01-31"})) == "every year on 31 January"
    assert R.words(R.check({"once": "2027-03-14"})) == "once, by 14 Mar 2027"
    for bad in ({"every": 1, "unit": "fortnight"}, {"every": 1, "unit": "day", "weekdays": [1]}, {"every": 1, "unit": "month", "from": "schedule"},
                {"once": "next week"}):  # fmt: skip
        with pytest.raises(R.RuleError):
            R.check(bad)
