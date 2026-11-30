"""Enrich: reading a company's register entry for what has changed, and when that looks like a change of ownership."""

from __future__ import annotations

from datetime import date

from app.modules.enrich import changes as C

TODAY = date(2026, 11, 30)
ORG = "ch:01234567"
PROFILE = {"number": "01234567", "name": "CROWN INN LTD", "status": "active", "created": "2009-03-04", "url": "https://ch/01234567", "previous_names": []}


def psc(name: str, notified: str | None = None, ceased_on: str | None = None, person: bool = True) -> dict:
    return {"name": name, "person": person, "kind": "individual", "control": ["owns 75% or more of the shares"], "notified": notified,
            "ceased_on": ceased_on, "ceased": bool(ceased_on)}  # fmt: skip


def officer(name: str, appointed: str | None = None, resigned: str | None = None) -> dict:
    return {"name": name, "role": "director", "appointed": appointed, "resigned": resigned, "corporate": False}


def kinds(changes: list[dict]) -> list[str]:
    return [c["kind"] for c in changes]


def test_a_new_controller_and_an_old_one_ceasing_close_together_read_as_a_change_of_ownership() -> None:
    got = C.derive(ORG, PROFILE, [], [psc("Jane Seller", "2016-04-06", "2026-10-01"), psc("Acme Holdings Ltd", "2026-10-05", None, person=False)],
                   [], [], today=TODAY)  # fmt: skip
    assert set(kinds(got)) == {"control_began", "control_ceased", "ownership_signal"}
    sig = next(c for c in got if c["kind"] == "ownership_signal")
    assert sig["detail"]["began"] == "Acme Holdings Ltd" and sig["detail"]["ceased"] == "Jane Seller" and sig["detail"]["basis"] == "control"
    assert sig["summary"].startswith("Possible change of ownership") and sig["happened_on"] == "2026-10-05"
    assert got[0]["kind"] in ("ownership_signal", "control_began") and C.headline(got) == sig["summary"]


def test_a_company_just_formed_has_a_first_controller_not_a_change_of_ownership() -> None:
    p = {**PROFILE, "created": "2026-09-01"}
    got = C.derive(ORG, p, [], [psc("Founder", "2026-09-01")], [], [], today=TODAY)
    assert kinds(got) == ["control_began"]


def test_a_new_controller_alone_is_recorded_but_is_not_a_signal() -> None:
    got = C.derive(ORG, PROFILE, [], [psc("Jane Smith", "2016-04-06"), psc("Newcomer", "2026-10-05")], [], [], today=TODAY)
    assert kinds(got) == ["control_began"]  # the 2016 notification is far outside the window


def test_several_changes_in_management_are_a_weaker_signal_and_say_so() -> None:
    got = C.derive(ORG, PROFILE, [officer("New Director", "2026-10-10"), officer("Old Director", "2005-01-01", "2026-10-12")], [], [], [], today=TODAY)
    assert set(kinds(got)) == {"officer_appointed", "officer_resigned", "ownership_signal"}
    sig = next(c for c in got if c["kind"] == "ownership_signal")
    assert sig["detail"]["basis"] == "management" and "could be routine" in sig["summary"]


def test_filings_that_matter_become_changes_and_routine_ones_do_not() -> None:
    filings = [{"date": "2026-11-02", "category": "gazette", "description": "First Gazette notice for compulsory strike-off", "type": "GAZ1", "id": "a"},
               {"date": "2026-10-20", "category": "address", "description": "Registered office address changed", "type": "AD01", "id": "b"},
               {"date": "2026-10-01", "category": "accounts", "description": "Accounts made up to 31 March 2026", "type": "AA", "id": "c"},
               {"date": "2024-01-01", "category": "gazette", "description": "old", "type": "GAZ2", "id": "d"}]  # fmt: skip
    got = C.derive(ORG, PROFILE, [], [], filings, [], today=TODAY)
    assert kinds(got) == ["gazette", "address_changed"] and got[0]["summary"].startswith("Gazette notice: First Gazette")


def test_charges_and_renames_and_a_change_of_status() -> None:
    p = {**PROFILE, "status": "liquidation", "previous_names": [{"name": "CROWN LEISURE LTD", "until": "2026-06-01"}]}
    charges = [{"status": "outstanding", "created": "2026-08-01", "satisfied": None, "holders": ["Bank plc"], "what": None},
               {"status": "fully-satisfied", "created": "2019-01-01", "satisfied": "2026-09-09", "holders": ["Other Bank"], "what": None}]  # fmt: skip
    got = C.derive(ORG, p, [], [], [], charges, today=TODAY, previous_status="active")
    assert set(kinds(got)) == {"charge_created", "charge_satisfied", "name_changed", "status"}
    assert next(c for c in got if c["kind"] == "status")["summary"] == "Status changed from active to liquidation"


def test_the_same_change_always_has_the_same_id() -> None:
    a = C.derive(ORG, PROFILE, [], [psc("Newcomer", "2026-10-05")], [], [], today=TODAY)
    b = C.derive(ORG, PROFILE, [], [psc("Newcomer", "2026-10-05")], [], [], today=date(2026, 12, 15))
    assert a[0]["id"] == b[0]["id"] and len(a[0]["id"]) == 24
    assert C.headline([]) is None


def test_one_party_starting_and_stopping_is_not_a_handover() -> None:
    got = C.derive(ORG, PROFILE, [], [psc("Acme Holdings Ltd", "2026-10-05", "2026-11-01", person=False)], [], [], today=TODAY)
    assert kinds(got) == ["control_ceased", "control_began"] or set(kinds(got)) == {"control_began", "control_ceased"}
    assert "ownership_signal" not in kinds(got)
