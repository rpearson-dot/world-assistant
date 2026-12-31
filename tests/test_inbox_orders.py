"""A shop's emails about an order: one card (what was swapped, what is missing, the slot), never jobs from its small print.
Made-up orders, in the general shape shops use."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from app.modules.inbox import extract, orders
from tests.test_inbox import PA, TZ, _cal, _outer, _people, db  # noqa: F401

SENT = date(2026, 12, 29)
TERMS = """Not happy with a substitution? You can give it back to our colleague and we will refund you.
If you don't want substitutions, change this in your account. We may substitute items that are out of stock.
Return faulty or poor quality items within 30 days. Return non-perishable items with your receipt within 30 days.
Refunds take 3 to 5 working days. Refund amount may be reduced for promotional items or vouchers.
No action is required.
"""
CHANGES = """Hello,
We've got your changes. Your order number is 1234567890.

Click and collect
Collection point: Exampleton Superstore
Wednesday 30 December 2026
2:00pm - 3:00pm
You can change your order until 11pm on Tuesday 29 December.

32 items
Order total: £84.10

""" + TERMS
RECEIPT = """Your receipt for order 1234567890
Collection: Wednesday 30 December, 2pm to 3pm

Substitutions (2)
You ordered
1 x Oat Drink Barista 1L £2.10
We've substituted with
1 x Soya Drink Unsweetened 1L £1.50
Large Brown Eggs x6 substituted with Large White Eggs x6

Unavailable items
Fresh Coriander 30g
Qty: 1
Limes Loose

Fridge
Semi Skimmed Milk 2.27L £1.55
Total paid £80.05

""" + TERMS


def _read(body: str, subject: str = "We got your changes - 1234567890") -> dict[str, Any]:
    return orders.read("no-reply@mail.sainsburys.co.uk", "Shop", subject, body, SENT)


def test_a_confirmation_is_one_order_with_its_slot_and_no_jobs() -> None:
    o = _read(CHANGES)
    assert (o["shop"], o["ref"], o["how"], o["total"], o["n_items"]) == ("Sainsbury's", "1234567890", "collection", "£84.10", 32)
    assert (o["date"], o["start_time"], o["end_time"], o["where"]) == ("2026-12-30", "14:00", "15:00", "Exampleton Superstore")
    assert o["substitutions"] == [] and o["missing"] == [] and not o["unread"] and not o["cancelled"]
    assert orders.jobs(o["shop"], CHANGES, SENT) == [] and not orders.wants_model(o, CHANGES)
    assert orders.title(o) == "Sainsbury's collection, Wed 30 Dec, 14:00 to 15:00"


def test_a_receipt_gives_what_was_swapped_and_what_is_missing() -> None:
    o = _read(RECEIPT, "Your receipt")
    assert o["substitutions"] == [{"ordered": "Oat Drink Barista 1L", "sent": "Soya Drink Unsweetened 1L"},
                                  {"ordered": "Large Brown Eggs", "sent": "Large White Eggs"}]  # fmt: skip
    assert o["missing"] == ["Fresh Coriander 30g", "Limes Loose"] and o["total"] == "£80.05"
    assert orders.title(o).endswith("2 substitutions, 2 missing")


@pytest.mark.parametrize("line", ["We've swapped Penne 500g for Fusilli 500g.", "Penne 500g was replaced with Fusilli 500g", "Substitutions\nPenne 500g → Fusilli 500g",
                                  "Fusilli 500g instead of Penne 500g", "Penne 500g\nSubstituted with\nFusilli 500g",
                                  "Substitutions\nOrdered: Penne 500g\nSubstitute: Fusilli 500g"])  # fmt: skip
def test_the_ways_a_swap_is_written(line: str) -> None:
    assert orders.substitutions(line) == [{"ordered": "Penne 500g", "sent": "Fusilli 500g"}]


def test_small_print_is_never_a_swap_a_slot_or_a_cancellation() -> None:
    o = _read(TERMS + "\nIf your order has been cancelled we will email you.\nStore open 8am - 10pm on Wednesday 30 December\nChange by Tuesday 29 December, 9pm - 11pm")
    assert not o["substitutions"] and not o["missing"] and not o["unread"] and not o["cancelled"]
    assert o["start_time"] != "21:00"
    assert _read("Your order 1234567890 has been cancelled.")["cancelled"]


def test_times_slots_are_written_in() -> None:
    got = [(s.strftime("%H:%M"), e.strftime("%H:%M")) for _, s, e in orders.ranges("2pm - 3pm, 2-3pm, 11-1pm, 14:00 to 15:00, 30-31 December, 3 to 5 days, £1.50 - 2.00")]
    assert got == [("14:00", "15:00"), ("14:00", "15:00"), ("11:00", "13:00"), ("14:00", "15:00")]


def test_only_shops_order_emails_are_read_as_orders() -> None:
    assert orders.is_order("shopping", "a@tesco.com", "Your order is confirmed", "")
    assert not orders.is_order("shopping", "a@tesco.com", "Half price on wine", "Shop now")
    assert not orders.is_order("school", "office@school.sch.uk", "Your lunch order 123456", "")
    assert orders.is_order("unsorted", "hi@shop.example", "Your order confirmation", "Order number: 9988776")
    assert not orders.is_order("unsorted", "hi@club.example", "Your kit order", "Bring £5 on Friday")
    # a forward whose first sender could not be read: known by its number and the shop it names
    for who in ("other", "unsorted", None):
        assert orders.is_order(who, "a@example.test", "Thanks for your order - 1234567890", "Your Sainsbury's click and collect")
    assert not orders.is_order("school", "a@example.test", "Thanks for your order - 1234567890", "Sainsbury's vouchers")
    assert not orders.is_order("other", "a@example.test", "Your order - 1234567890", "The next one boots up in Iceland")
    o = orders.read("a@example.test", "Person A", "Thanks for your order - 1234567890", "Your Sainsbury's click and collect", SENT)
    assert o["shop"] == "Sainsbury's" and o["ref"] == "1234567890"  # not the name of who forwarded it


def test_the_models_answer_counts_only_where_the_email_says_it() -> None:
    body = "We've had to substitute some products.\nPenne 500g / Fusilli 500g\nYour collection time is Wednesday 30 December from 2pm until 3pm"
    o = _read(body)
    assert o["unread"] and orders.wants_model(o, body)
    got = orders.add_model(o, {"substitutions": [{"ordered": "Penne 500g", "sent": "Fusilli 500g"}, {"ordered": "Penne 500g", "sent": "Caviar"},
                                                 {"ordered": "Review substitution offer", "sent": "Fusilli 500g"}],
                               "missing": ["Champagne"], "date": "2026-12-30", "start_time": "14:00", "end_time": "15:00"}, body, SENT)  # fmt: skip
    assert got["substitutions"] == [{"ordered": "Penne 500g", "sent": "Fusilli 500g"}] and got["missing"] == [] and not got["unread"]
    assert (got["date"], got["start_time"]) == ("2026-12-30", "14:00")
    assert orders.add_model({**o, "start_time": None, "date": None}, {"date": "2027-01-05", "start_time": "09:00"}, body, SENT)["date"] is None
    assert orders.add_model(o, "nonsense", body, SENT) == o


def test_real_jobs_are_still_raised() -> None:
    assert orders.jobs("Argos", "Your payment was declined.", SENT)[0]["what"].startswith("Pay Argos again")
    assert orders.jobs("Argos", "Collect it by Friday 8 January.", SENT)[0]["due"] == "2027-01-08"
    assert orders.jobs("Argos", "If your payment was declined, call us.", SENT) == []


def test_small_print_is_dropped_from_any_email_and_instructions_are_not_shopping() -> None:
    got = extract.tidy({"events": [], "decisions": [], "actions": [{"what": w} for w in (
        "No action required", "Return faulty or poor quality items within 30 days", "Get refund within 3-5 days",
        "Refund amount may be reduced for promotional items or vouchers", "Return the consent form within 5 days", "Reply by Friday")],
        "orders": [{"items": [], "add_to_list": ["Review substitution offer details", "Cake sale: 12 buns"]}]})  # fmt: skip
    assert [a["what"] for a in got["actions"]] == ["Return the consent form within 5 days", "Reply by Friday"]
    assert got["orders"][0]["add_to_list"] == ["Cake sale: 12 buns"]


def _mail(body: str, subject: str, sent: datetime) -> bytes:
    fwd = (f"---------- Forwarded message ---------\nFrom: Shop <no-reply@sainsburys.co.uk>\nDate: {sent:%a, %d %b %Y at %H:%M}\n"
           f"Subject: {subject}\nTo: <a@example.test>\n\n{body}")  # fmt: skip
    return _outer(fwd, "Fwd: " + subject).as_bytes()


def test_an_order_is_one_card_kept_up_to_date_and_its_slot_goes_in_the_calendar(db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    import httpx
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import mailbox
    from app.modules.inbox import pipeline as P
    from app.people import mail

    told: list[str] = []
    sent: list[str] = []

    async def tell(_e: Any, _k: str, title: str, body: str, _p: Any) -> None:
        told.append(title + ": " + body)

    async def send(_cfg: Any, _pw: str, m: Any) -> None:
        sent.append(str(m["Subject"]) + _cal(m))

    async def current(_r: Any) -> Any:
        return people.Person(PA, "Person A", "admin")

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(mailbox, "send", send)
    monkeypatch.setattr(people, "current_person", current)
    monkeypatch.setattr(P, "key_value", lambda name: "app-pw" if name == P.MAILBOX_KEY else "")
    now = datetime.now(TZ)
    day = now + timedelta(days=2)
    on = f"{day:%A} {day.day} {day:%B %Y}"
    conf = CHANGES.replace("Wednesday 30 December 2026", on).replace("until 11pm on Tuesday 29 December", "online")
    receipt = RECEIPT.replace("Wednesday 30 December, 2pm to 3pm", on + ", 4pm to 5pm")

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None

        async def take(uid: int, body: str, subject: str, ago: int) -> None:
            await P.collect(engine, fetched={"uidvalidity": 1, "messages": [(uid, _mail(body, subject, now - timedelta(hours=ago)), None)]})

        async def props(state: str = "proposed") -> list[dict[str, Any]]:
            async with engine.connect() as conn:
                return [dict(r) for r in (await conn.execute(text("SELECT id, message_id, kind, state, data FROM inbox_proposal WHERE state = :s ORDER BY id"), {"s": state})).mappings()]

        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await mail.add(conn, PA, "a@example.test")
                await mail.set_permission(conn, PA, True)
            await P.save_settings(engine, {**P.DEFAULTS, "enabled": True, "address": "family@example.test", "auto": {"shopping": True}})
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                await take(1, conf, "Your order 1234567890 is confirmed", 9)
                await take(2, conf, "We got your changes - 1234567890", 8)
                one = await props()
                assert len(one) == 1 and one[0]["kind"] == "order" and one[0]["data"]["offer_calendar"]  # two emails, one card; and it asks
                assert told[-1].startswith("Your order: Sainsbury's collection")
                r = (await c.post(f"/v1/inbox/proposals/{one[0]['id']}/calendar", json={"people": [PA]})).json()
                assert r["sent"]["ok"] and not r["stays"] and "Collect the Sainsbury's order" in sent[-1] and "METHOD:REQUEST" in sent[-1]
                assert await props() == []  # nothing else to look at
                assert (await c.post(f"/v1/inbox/proposals/{one[0]['id']}/calendar")).status_code == 409
                await take(3, conf, "We got your changes - 1234567890", 7)
                assert await props() == [] and "Nothing to do" in told[-1]  # it is in the calendar already

                await take(4, receipt, "Your receipt for order 1234567890", 2)
                [p] = await props()
                assert len(p["data"]["substitutions"]) == 2 and p["data"]["missing"] == ["Fresh Coriander 30g", "Limes Loose"]
                assert p["data"]["calendar"]["same"] is False and "2 substitutions, 2 missing" in told[-1]
                r = (await c.post(f"/v1/inbox/proposals/{p['id']}/calendar")).json()
                assert r["stays"] and "SEQUENCE:1" in sent[-1]  # the same entry, moved
                assert len([e for e in await props("accepted") if e["kind"] == "event"]) == 1
                [p] = await props()
                assert p["data"]["calendar"]["same"] and not p["data"]["offer_calendar"]
                await take(5, conf, "Your order 1234567890 is confirmed", 30)  # an old one read late
                assert [x["id"] for x in await props()] == [p["id"]]
                assert (await c.post(f"/v1/inbox/messages/{p['message_id']}/ignore")).json() == {"ignored": 1}
                await take(6, receipt, "Your receipt for order 1234567890", 1)
                assert await props() == []  # seen already

                await take(7, "Your order 1234567890 has been cancelled.", "Your order is cancelled", 0)
                [p] = await props()
                assert p["data"]["cancelled"] and p["data"]["calendar"]
                assert (await c.post(f"/v1/inbox/proposals/{p['data']['calendar']['id']}/cancel")).status_code == 200 and "METHOD:CANCEL" in sent[-1]

                # the update: an order email's old suggestions go, a school's stay
                async with engine.begin() as conn:
                    await conn.execute(text("DELETE FROM app_setting WHERE key = :k"), {"k": P.ORDERS_KEY})
                    await conn.execute(text("UPDATE inbox_proposal SET state = 'ignored' WHERE state = 'proposed'"))
                    mid = (await conn.execute(text("SELECT id FROM inbox_message WHERE uid = 6"))).scalar()
                    await conn.execute(text("INSERT INTO inbox_proposal (message_id, kind, data) SELECT :m, 'action', '{\"what\": \"No action required\"}' FROM generate_series(1, 5)"), {"m": mid})
                await P.read_waiting(engine)
                assert not [x for x in await props() if x["kind"] == "action"]
                async with engine.connect() as conn:
                    assert (await P._get(conn, P.ORDERS_KEY))["emails"] == 1
                assert await P.reread_orders(engine) == 0
        finally:
            await engine.dispose()

    asyncio.run(go())
