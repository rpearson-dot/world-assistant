"""The shared inbox: forwards unwrapped (attached, Gmail, Apple Mail, Outlook, nested), only permitted people's mail read
(and only when Gmail says its signature passed), senders sorted, dates read, attachments turned into text, links sorted
so nothing that acts is opened, the model's answer checked, invitations built, and the whole path from a collected email
to proposals, an accepted event's invitation and an accepted thing to do on Home and life."""

from __future__ import annotations

import asyncio
import importlib
import io
import json
import os
import uuid
import zipfile
from datetime import UTC, date, datetime, time
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app.modules.inbox import admit, docs, extract, invite, links, llm, sort, unwrap
from app.modules.inbox import dates as D

URL = os.environ.get("WA_TEST_DATABASE_URL")
TZ = ZoneInfo("Europe/London")
AR_PASS = "mx.google.com; dkim=pass header.i=@example.test header.s=s1 header.b=abc; spf=pass smtp.mailfrom=a@example.test; dmarc=pass (p=NONE) header.from=example.test"


# --- dates ------------------------------------------------------------------------------------------------------------


def test_dates_in_the_ways_letters_write_them() -> None:
    ref = date(2026, 12, 14)  # a Monday
    got = [f.day for f in D.dates("Trip on Friday 9 January; forms by 9th Jan 2027, or 09/01/27. Party tomorrow and next Monday.", ref)]
    assert got == [date(2027, 1, 9), date(2027, 1, 9), date(2027, 1, 9), date(2026, 12, 15), date(2026, 12, 21)]
    assert [f.day for f in D.dates("January 16th", ref)] == [date(2027, 1, 16)]
    assert [f.day for f in D.dates("on 10 December", ref)] == [date(2026, 12, 10)]  # within the week before: this year


def test_times_and_money() -> None:
    t = D.times("Doors 3.30-5pm, then 18:00 to 19:30 and lunch at noon")
    assert (t[0][1], t[0][2]) == (time(15, 30), time(17, 0))
    assert (t[1][1], t[1][2]) == (time(18, 0), time(19, 30))
    assert t[2][1] == time(12, 0)
    assert D.amounts("It costs £12.50 (or £1,200 for the term)") == ["£12.50", "£1,200"]


# --- unwrapping forwards ----------------------------------------------------------------------------------------------


def _outer(body: str, subject: str = "Fwd: Year 6 trip", sender: str = "Person A <a@example.test>") -> EmailMessage:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = sender, "family@example.test", subject, "Mon, 14 Dec 2026 20:00:00 +0000"
    m["Authentication-Results"] = AR_PASS
    m.set_content(body)
    return m


def test_a_gmail_forward_gives_the_school_as_sender_and_its_date() -> None:
    body = ("Can we do this one?\n\n---------- Forwarded message ---------\nFrom: Office <office@school.sch.uk>\n"
            "Date: Fri, 11 Dec 2026 at 09:15\nSubject: Year 6 trip\nTo: <a@example.test>\n\nDear parents,\nThe trip is on Friday 9 January.")  # fmt: skip
    u = unwrap.unwrap(_outer(body))
    assert (u.from_addr, u.from_name, u.subject, u.how) == ("office@school.sch.uk", "Office", "Year 6 trip", "inline")
    assert u.date == datetime(2026, 12, 11, 9, 15, tzinfo=TZ) and u.note == "Can we do this one?"
    assert u.text.startswith("Dear parents") and "Forwarded" not in u.text


def test_apple_mail_and_outlook_forwards() -> None:
    apple = ("Begin forwarded message:\n\nFrom: Cubs Leader <leader@scouts.example>\nSubject: Camp\nDate: 10 December 2026 at 18:02:11 GMT\n"
             "To: a@example.test\n\nCamp is 14-16 February.")  # fmt: skip
    u = unwrap.unwrap(_outer(apple))
    assert (u.from_addr, u.subject, u.date) == ("leader@scouts.example", "Camp", datetime(2026, 12, 10, 18, 2, 11, tzinfo=UTC))
    outlook = ("FYI\n\n________________________________\nFrom: Shop <orders@shop.example>\nSent: Thursday, December 10, 2026 9:00 AM\n"
               "To: Person A <a@example.test>\nSubject: Your order\n\nArriving Saturday.")  # fmt: skip
    u = unwrap.unwrap(_outer(outlook))
    assert (u.from_addr, u.subject, u.note) == ("orders@shop.example", "Your order", "FYI")
    assert u.date == datetime(2026, 12, 10, 9, 0, tzinfo=TZ)  # a time as written: the household's


def test_a_forward_of_a_forward_is_unwrapped_to_the_innermost() -> None:
    body = ("from B\n\n---------- Forwarded message ---------\nFrom: Person B <b@example.test>\nDate: Fri, 11 Dec 2026 at 10:00\n"
            "Subject: Fwd: Letter\n\nsee below\n\n---------- Forwarded message ---------\nFrom: Office <office@school.sch.uk>\n"
            "Date: Thu, 10 Dec 2026 at 08:00\nSubject: Letter\n\nNon-uniform day on Friday 18 December.")  # fmt: skip
    u = unwrap.unwrap(_outer(body))
    assert u.from_addr == "office@school.sch.uk" and u.note == "from B" and u.text.startswith("Non-uniform")


def test_forwarded_as_an_attachment_keeps_the_original_whole() -> None:
    orig = EmailMessage()
    orig["From"], orig["Subject"], orig["Date"] = "Office <office@school.sch.uk>", "Letter", "Thu, 10 Dec 2026 08:00:00 +0000"
    orig.set_content("Please return the form by 6 January.")
    orig.add_attachment(b"%PDF-1.4 not really", maintype="application", subtype="pdf", filename="letter.pdf")
    outer = _outer("see attached")
    outer.add_attachment(orig)
    u = unwrap.unwrap(outer)
    assert (u.from_addr, u.subject, u.how, u.note) == ("office@school.sch.uk", "Letter", "attached", "see attached")
    assert [a.name for a in u.attachments] == ["letter.pdf"]


def test_a_message_that_is_not_a_forward_is_its_own_original() -> None:
    u = unwrap.unwrap(_outer("Just a note: buy milk", subject="milk"))
    assert (u.from_addr, u.forwarded, u.text) == ("a@example.test", False, "Just a note: buy milk")


def test_a_bill_gives_one_payment_and_no_contact_lines_yes_no_choices_or_tariff_switching() -> None:
    got = extract.tidy({"actions": [{"what": "Pay energy bill", "due": "2027-01-02"}, {"what": "Review and pay electricity charges", "due": "2026-12-28"},
                              {"what": "Review and pay gas charges", "due": "2026-12-28"}, {"what": "Call 0808 000 0000 or minicom 0800 000 0001"},
                              {"what": "Email hello@supplier.example"}, {"what": "Call the school about the trip"}],
                  "decisions": [{"question": "Would you like to switch your tariff or supplier?", "options": [{"choice": "Fixed Jan28"}]},
                                {"question": "Would you like to get a helping hand?", "options": [{"choice": "Yes"}, {"choice": "No"}], "link": "the form"},
                                {"question": "Join the register", "link": "https://supplier.example/psr", "options": [{"choice": "Join"}]}]})  # fmt: skip
    assert [a["what"] for a in got["actions"]] == ["Pay energy bill", "Call the school about the trip"]
    assert [d["question"] for d in got["decisions"]] == ["Would you like to get a helping hand?", "Join the register"]
    assert got["decisions"][0]["options"] == [] and got["decisions"][0]["link"] is None
    assert got["decisions"][1]["link"] == "https://supplier.example/psr"


# --- admitting --------------------------------------------------------------------------------------------------------


def test_only_permitted_people_with_a_passing_signature_are_read() -> None:
    from app.people import Person

    who = {"a@example.test": Person("pa", "Person A", "user")}
    m = _outer("x")
    assert admit.check(m, "a@example.test", who)[0] is not None
    assert admit.check(m, "c@example.test", who)[0] is None  # not allowed
    bad = _outer("x")
    del bad["Authentication-Results"]
    bad["Authentication-Results"] = "mx.google.com; dkim=fail header.i=@example.test; dmarc=fail header.from=example.test"
    assert admit.check(bad, "a@example.test", who)[0] is None
    forged = _outer("x")
    del forged["Authentication-Results"]
    forged["Authentication-Results"] = "evil.example; dkim=pass header.i=@example.test"
    assert "not the mailbox's own server" in admit.check(forged, "a@example.test", who)[1]
    other = _outer("x")
    del other["Authentication-Results"]
    other["Authentication-Results"] = "mx.google.com; dkim=pass header.i=@attacker.example; dmarc=fail header.from=example.test"
    assert admit.check(other, "a@example.test", who)[0] is None  # signed, but by someone else's domain


def _fwd(ar: str, sender: str = "Shop <orders@shop.example>") -> EmailMessage:
    m = _outer("Your order is on its way", subject="Your order", sender=sender)
    del m["Authentication-Results"]
    m["Authentication-Results"] = ar
    return m


def test_mail_forwarded_automatically_by_one_of_the_household_is_read() -> None:
    from app.people import Person

    pa = Person("pa", "Person A", "user")
    who = {"a.person@icloud.com": pa, "b.person@gmail.com": Person("pb", "Person B", "user")}
    icloud = ("mx.google.com; dkim=pass header.i=@shop.example header.s=s1; arc=pass (i=1 spf=pass dkim=pass dkdomain=shop.example "
              "dmarc=pass fromdomain=shop.example); spf=pass (google.com: domain of a.person@icloud.com designates 192.0.2.1 as "
              "permitted sender) smtp.mailfrom=a.person@icloud.com; dmarc=pass (p=NONE) header.from=shop.example")  # fmt: skip
    person, why = admit.check(_fwd(icloud), "orders@shop.example", who)
    assert person is pa and "forwarded automatically by a.person@icloud.com" in why
    gmail = ("mx.google.com; dkim=pass header.i=@shop.example; spf=pass (google.com: domain of b.person+caf_=family=example.test@gmail.com "
             "designates 192.0.2.2 as permitted sender) smtp.mailfrom=\"b.person+caf_=family=example.test@gmail.com\"")  # fmt: skip
    assert admit.check(_fwd(gmail), "orders@shop.example", who)[0].id == "pb"
    sealed = "mx.google.com; dkim=fail header.i=@shop.example; arc=pass (i=1 dkim=pass dkdomain=shop.example); spf=pass smtp.mailfrom=a.person@icloud.com"
    assert admit.check(_fwd(sealed), "orders@shop.example", who)[0] is pa  # the forwarder's seal vouches for the original
    forged = "mx.google.com; dkim=fail header.i=@shop.example; arc=none; spf=pass smtp.mailfrom=a.person@icloud.com; dmarc=fail header.from=shop.example"
    assert "did not check out" in admit.check(_fwd(forged), "orders@shop.example", who)[1]
    not_spf = "mx.google.com; dkim=pass header.i=@shop.example; spf=softfail smtp.mailfrom=a.person@icloud.com"
    assert admit.check(_fwd(not_spf), "orders@shop.example", who)[0] is None
    own_domain = {"a@example.test": pa}  # anyone can send as a small domain's address unless SPF is strict: providers only
    assert admit.check(_fwd("mx.google.com; dkim=pass header.i=@shop.example; spf=pass smtp.mailfrom=a@example.test"),
                       "orders@shop.example", own_domain)[0] is None  # fmt: skip
    quoted = "mx.google.com; arc=pass (i=1 spf=pass smtp.mailfrom=a.person@icloud.com dkim=pass dkdomain=shop.example); spf=none"
    assert admit.check(_fwd(quoted), "orders@shop.example", who)[0] is None  # a result inside the ARC comment is not the mailbox's own


def _invite(organiser: str, ar: str) -> EmailMessage:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "Person A <noreply@email.apple.com>", "family@example.test", "Person A invited you to Swimming"
    m["Authentication-Results"] = ar
    m.set_content("Person A invited you to Swimming")
    m.add_attachment(("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Swimming\r\nORGANIZER;CN=Person A:mailto:\r\n "
                      f"{organiser}\r\nATTENDEE;CN=Family:mailto:family@example.test\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n").encode(),
                     maintype="text", subtype="calendar", filename="invite.ics")  # fmt: skip
    return m


def test_apples_stand_in_organiser_is_read_as_the_persons_own_address() -> None:
    """Apple may give a made-up address as the organiser and the person's own in EMAIL; a chosen name is never taken for it."""
    from app.people import Person

    who = {"a.person@icloud.com": Person("pa", "Person A", "user")}
    signed = "mx.google.com; dkim=pass header.i=@email.apple.com; dmarc=pass header.from=email.apple.com"

    def sent(line: str) -> tuple[Any, str]:
        m = EmailMessage()
        m["From"], m["Authentication-Results"] = "noreply@email.apple.com", signed
        m.set_content("You are invited")
        m.add_attachment(f"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n{line}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n".encode(), maintype="text", subtype="calendar", filename="i.ics")
        return admit.check(m, "noreply@email.apple.com", who)

    for ok in ("ORGANIZER;CN=Person A;EMAIL=A.Person@icloud.com:mailto:2_gezd@imip.me.com", 'ORGANIZER;EMAIL="a.person@icloud.com";CN="A: the person":mailto:2_gezd@imip.me.com',
               "ORGANIZER;CN=Person A;EMAIL=a.person@icloud.com:/abc/principal/"):  # fmt: skip
        assert sent(ok)[0] is not None and sent(ok)[1].startswith(admit.APPLE_INVITE), ok
    for no in ('ORGANIZER;CN="x;EMAIL=a.person@icloud.com";EMAIL=stranger@icloud.com:mailto:2_gezd@imip.me.com', "ORGANIZER;CN=Person A:mailto:2_gezd@imip.me.com",
               'ORGANIZER;CN="x;EMAIL=a.person@icloud.com":mailto:2_gezd@imip.me.com', "ORGANIZER;EMAIL=a.person@icloud.com:mailto:stranger@other.example"):  # fmt: skip
        assert sent(no)[0] is None and "organised by" in sent(no)[1], no


def test_an_apple_invitation_from_one_of_the_household_is_read_and_noted_unless_offered() -> None:
    from app.modules.inbox import pipeline as P
    from app.people import Person

    who = {"a.person@icloud.com": Person("pa", "Person A", "user")}
    signed = "mx.google.com; dkim=pass header.i=@email.apple.com; spf=pass smtp.mailfrom=noreply@email.apple.com; dmarc=pass header.from=email.apple.com"
    person, why = admit.check(_invite("a.person@icloud.com", signed), "noreply@email.apple.com", who)
    assert person.id == "pa" and why.startswith(admit.APPLE_INVITE)
    assert admit.check(_invite("stranger@icloud.com", signed), "noreply@email.apple.com", who)[0] is None
    unsigned = "mx.google.com; dkim=fail header.i=@email.apple.com; dmarc=fail header.from=email.apple.com"
    assert admit.check(_invite("a.person@icloud.com", unsigned), "noreply@email.apple.com", who)[0] is None
    assert P.noted_invite({"why": why + "; unsorted"}, {"apple_invites": "note"})
    assert not P.noted_invite({"why": why}, {"apple_invites": "offer"})
    assert not P.noted_invite({"why": "DKIM passed"}, {})


# --- sorting and links ------------------------------------------------------------------------------------------------


def test_senders_are_sorted_by_known_services_then_rules() -> None:
    assert sort.category("noreply@parentpay.com", {})[0] == "school"
    assert sort.category("office@stmary.herts.sch.uk", {})[0] == "school"
    assert sort.category("x@onlinescoutmanager.co.uk", {})[0] == "activities"
    assert sort.category("orders@mail.tesco.com", {})[0] == "shopping"
    assert sort.category("club@example.org", {})[0] == "unsorted"
    assert sort.category("club@example.org", {"example.org": "activities"})[0] == "activities"
    assert sort.category("club@example.org", {"club@example.org": "other", "example.org": "activities"})[0] == "other"


def test_links_that_act_are_never_read() -> None:
    s = "office@school.sch.uk"
    assert links.sort("https://www.parentpay.com/pay?x=1", s, [])["how"] == "open-yourself"
    assert links.sort("https://school.sch.uk/unsubscribe?id=3", s, [])["how"] == "open-yourself"
    assert links.sort("https://forms.gle/abc", s, [])["how"] == "open-yourself"
    assert links.sort("https://www.school.sch.uk/letters/trip.pdf", s, [])["how"] == "read"  # the sender's own site
    assert links.sort("https://newsletter.example/dec", s, [])["how"] == "listed"
    assert links.sort("https://newsletter.example/dec", s, ["newsletter.example"])["how"] == "read"
    safe = "https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.school.sch.uk%2Fterm-dates&data=x"
    assert links.decode(safe) == "https://www.school.sch.uk/term-dates"
    assert links.sort(safe, s, [])["how"] == "read"
    assert links.sort("https://u1.ct.sendgrid.net/ls/click?upn=" + "A" * 80, s, [])["how"] == "open-yourself"


def test_the_reader_refuses_private_addresses() -> None:
    async def resolve(host: str) -> list[str]:
        return ["10.0.0.5"]

    async def go() -> None:
        r = links.Reader(resolve=resolve)
        try:
            with pytest.raises(links.FetchError):
                await r._check("https://school.example/x")
        finally:
            await r.aclose()

    asyncio.run(go())


# --- documents --------------------------------------------------------------------------------------------------------


def _pdf(text_: str) -> bytes:
    """A one-page PDF with a line of text (enough for pdftotext)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text_}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]  # fmt: skip
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


@pytest.mark.skipif(not docs.available()["pdftotext"], reason="needs poppler-utils")
def test_a_pdf_is_read_page_by_page() -> None:
    d = docs.read("letter.pdf", "application/pdf", _pdf("Trip on Friday 9 January, bring a packed lunch"), TZ)
    assert d.kind == "pdf" and "packed lunch" in d.pages[0] and not d.form


def test_word_and_excel_files_and_their_limits() -> None:
    buf = io.BytesIO()
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body><w:p><w:r><w:t>Sports day</w:t></w:r></w:p>'
                                        f"<w:p><w:r><w:t>Friday 3 July</w:t></w:r></w:p></w:body></w:document>")  # fmt: skip
    assert docs.read("a.docx", "application/octet-stream", buf.getvalue(), TZ).pages == ["Sports day\nFriday 3 July"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
    assert "DTD" in docs.read("b.docx", "", buf.getvalue(), TZ).note
    s = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{s}"><si><t>INSET day</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{s}"><sheetData><row><c t="s"><v>0</v></c><c><v>46027</v></c></row></sheetData></worksheet>')
    assert docs.read("t.xlsx", "", buf.getvalue(), TZ).pages == ["INSET day | 2026-01-05"]


def test_calendar_files_become_events() -> None:
    ics = ("BEGIN:VCALENDAR\r\nMETHOD:PUBLISH\r\nBEGIN:VEVENT\r\nUID:1\r\nSUMMARY:Cubs camp\\, Hertford\r\nDTSTART;VALUE=DATE:20270214\r\n"
           "DTEND;VALUE=DATE:20270217\r\nLOCATION:Camp site\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:2\r\nSUMMARY:Parents evening\r\n"
           "DTSTART;TZID=Europe/London:20270120T173000\r\nDTEND:20270120T190000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")  # fmt: skip
    d = docs.read("invite.ics", "text/calendar", ics.encode(), TZ)
    ev = extract.from_calendar(d.events, TZ)
    assert ev[0] == {"what": "Cubs camp, Hertford", "date": "2027-02-14", "end_date": "2027-02-16", "start_time": None, "end_time": None,
                     "where": "Camp site", "who": [], "bring": None, "cost": None, "source": "calendar file", "repeats": False}  # fmt: skip
    assert (ev[1]["date"], ev[1]["start_time"], ev[1]["end_time"]) == ("2027-01-20", "17:30", "19:00")


# --- extracting -------------------------------------------------------------------------------------------------------


def test_without_a_model_dated_lines_become_events_and_things_to_do() -> None:
    found = extract.by_rules([("email", "The trip is on Friday 9 January, 9am-3pm.\nPlease return the consent form by 6 January, £12.")], date(2026, 12, 14))
    assert found["events"][0]["date"] == "2027-01-09" and found["events"][0]["start_time"] == "09:00"
    assert found["actions"][0]["due"] == "2027-01-06" and found["actions"][0]["cost"] == "£12"


def test_payment_and_form_links_become_things_to_do_and_names_mean_people() -> None:
    lk = [links.sort("https://www.parentpay.com/x", "a@school.sch.uk", []), links.sort("https://forms.gle/abc", "a@school.sch.uk", [])]
    acts = extract.link_actions(lk, ["2027-01-06"])
    assert [a["what"] for a in acts] == ["Pay online (www.parentpay.com)", "Reply on the form"] and acts[0]["due"] == "2027-01-06"
    assert extract.people_for(["Year 6"], "", {"Year 6": "p1", "Cubs": "p2"}) == ["p1"]
    assert extract.people_for([], "for cubs this week", {"Year 6": "p1", "Cubs": "p2"}) == ["p2"]


def test_only_relevant_chunks_go_to_the_model() -> None:
    secs = [("email", "Hello"), ("news.pdf page 1", "Our values and ethos " * 50), ("news.pdf page 2", "Non-uniform day on Friday 18 December, bring £1")]
    got = extract.chunks(secs, [], date(2026, 12, 14))
    assert len(got) == 1 and "[email]" in got[0] and "page 2" in got[0] and "page 1" not in got[0]


def test_the_models_answer_is_checked_item_by_item() -> None:
    got = llm.checked({"events": [{"what": "Trip", "date": "2027-01-09"}, {"date": "x"}], "actions": "nope", "orders": [], "info": "A trip"})
    assert [e["what"] for e in got["events"]] == ["Trip"] and got["actions"] == [] and got["dropped"] == 1
    assert llm.checked("not json")["dropped"] == 1
    tidy = extract.tidy({"events": [{"what": "a", "date": "2027-13-01"}, {"what": "b", "date": "2027-01-02", "start_time": "25:00"}], "actions": [], "orders": []})
    assert [(e["what"], e["start_time"]) for e in tidy["events"]] == [("b", None)]


def test_a_hosted_model_needs_consent_and_each_kind_is_asked_its_own_way() -> None:
    import httpx

    seen: list[dict[str, Any]] = []
    answer = {"events": [{"what": "Trip", "date": "2027-01-09"}], "actions": [], "orders": [], "info": "trip"}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append({"url": str(req.url), "headers": dict(req.headers), "body": json.loads(req.content)})
        if "anthropic" in str(req.url):
            return httpx.Response(200, json={"content": [{"type": "tool_use", "name": "record", "input": answer}]})
        if "/api/chat" in str(req.url):
            return httpx.Response(200, json={"message": {"content": json.dumps(answer)}})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            with pytest.raises(llm.LLMError):
                await llm.ask({"kind": "anthropic"}, "k", "x", "2026-12-14", client=c)
            a = await llm.ask({"kind": "anthropic", "hosted_ok": True}, "k", "x", "2026-12-14", client=c)
            o = await llm.ask({"kind": "ollama", "url": "http://ollama:11434", "model": "m"}, "", "x", "2026-12-14", client=c)
            p = await llm.ask({"kind": "openai", "url": "http://lmstudio:1234/v1", "model": "m"}, "", "x", "2026-12-14", client=c)
            assert a["events"][0]["what"] == o["events"][0]["what"] == p["events"][0]["what"] == "Trip"

    asyncio.run(go())
    assert seen[0]["headers"]["x-api-key"] == "k" and seen[0]["body"]["tool_choice"]["name"] == "record"
    assert seen[1]["body"]["format"]["required"] == ["events", "actions", "orders", "decisions", "info", "document"] and seen[1]["body"]["options"]["num_thread"] == 6
    assert seen[2]["url"] == "http://lmstudio:1234/v1/chat/completions" and "authorization" not in seen[2]["headers"]


# --- invitations ------------------------------------------------------------------------------------------------------


def test_an_invitation_is_a_proper_calendar_request() -> None:
    ev = {"what": "Cubs camp, Hertford", "date": "2027-02-14", "end_date": "2027-02-16", "where": "Camp site"}
    cal = invite.calendar("REQUEST", "u1@world-assistant", 0, ev, "family@example.test", ["a@example.test"], TZ, "Bring: a sleeping bag",
                          now=datetime(2026, 12, 14, tzinfo=UTC))  # fmt: skip
    assert "DTSTART;VALUE=DATE:20270214\r\n" in cal and "DTEND;VALUE=DATE:20270217\r\n" in cal
    assert "SUMMARY:Cubs camp\\, Hertford" in cal and "METHOD:REQUEST" in cal and "ATTENDEE;" in cal
    timed = {"what": "Parents evening", "date": "2027-01-20", "start_time": "17:30"}
    cal = invite.calendar("CANCEL", "u1@world-assistant", 2, timed, "family@example.test", ["a@example.test"], TZ)
    assert "DTSTART:20270120T173000Z" in cal and "DTEND:20270120T183000Z" in cal and "STATUS:CANCELLED" in cal and "SEQUENCE:2" in cal
    m = invite.message("REQUEST", cal, timed, "family@example.test", ["a@example.test"], TZ, "")
    assert any(p.get_content_type() == "text/calendar" and p.get_param("method") == "REQUEST" for p in m.walk())
    assert all(len(line.encode()) <= 75 for line in invite.calendar("REQUEST", "u", 0, {**ev, "what": "x" * 200}, "f@e.test", [], TZ).split("\r\n"))
    assert invite.feed_ok("https://calendar.google.com/calendar/ical/x%40group/private-abc/basic.ics")
    assert not invite.feed_ok("http://calendar.google.com/calendar/ical/x/basic.ics") and not invite.feed_ok("https://evil.example/ical/x")


# --- the whole path, with a database ----------------------------------------------------------------------------------


@pytest.fixture
def db() -> Any:
    if not URL:
        pytest.skip("needs WA_TEST_DATABASE_URL")
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(URL)
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS inbox_rating, record, inbox_sent, inbox_proposal, inbox_rule, inbox_message, person_email, person_oidc, person CASCADE"))
        conn.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("DELETE FROM app_setting WHERE key LIKE 'inbox.%'"))
        conn.execute(text("CREATE TABLE person (id uuid primary key, name text, role text, login text, created_at timestamptz default now(), disabled_at timestamptz)"))
        conn.execute(text("CREATE TABLE person_oidc (person_id uuid primary key references person(id) on delete cascade, issuer text, subject text, email text)"))
        with Operations.context(MigrationContext.configure(conn)):
            for name in ("0101_person_email", "0102_inbox", "0103_records", "0104_inbox_rating", "0109_inbox_handed", "0110_kinds"):
                importlib.import_module(f"migrations.versions.{name}").upgrade()
    yield URL
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS inbox_rating, record, inbox_sent, inbox_proposal, inbox_rule, inbox_message, person_email, person_oidc, person CASCADE"))
    sync.dispose()


PA, PB, PC = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())


def _people(conn: Any) -> None:
    conn.execute(text("INSERT INTO person (id, name, role) VALUES (CAST(:a AS uuid), 'Person A', 'admin'), (CAST(:b AS uuid), 'Person B', 'user'), "
                      "(CAST(:c AS uuid), 'Person C', 'user')"), {"a": PA, "b": PB, "c": PC})  # fmt: skip


def test_addresses_come_from_pocket_id_and_the_people_page_and_a_shared_one_belongs_to_nobody(db: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.people import addresses_of, mail, mail_senders

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await conn.execute(text("INSERT INTO person_oidc (person_id, issuer, subject, email) VALUES (CAST(:a AS uuid), 'i', 's', 'A@Example.test')"), {"a": PA})
                await mail.add(conn, PA, "a.work@example.test")
                await mail.add(conn, PB, "b@example.test")
                await conn.execute(text("INSERT INTO person_oidc (person_id, issuer, subject, email) VALUES (CAST(:c AS uuid), 'i', 's2', 'b@example.test')"), {"c": PC})
                await mail.set_permission(conn, PA, True)
                await mail.set_permission(conn, PB, True)
                with pytest.raises(ValueError):
                    await mail.add(conn, PA, "not an address")
            s = await mail_senders(engine)
            assert set(s) == {"a@example.test", "a.work@example.test"}  # B's address is C's in Pocket ID too: a clash
            assert s["a@example.test"].id == PA
            assert sorted(await addresses_of(engine, PA)) == ["a.work@example.test", "a@example.test"]
            async with engine.connect() as conn:
                every = await mail.all_addresses(conn)
            assert every[PB][0]["clash"] and every[PA][1]["sources"] == ["pocketid"]
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE person SET disabled_at = now() WHERE id = CAST(:a AS uuid)"), {"a": PA})
            assert await mail_senders(engine) == {}
        finally:
            await engine.dispose()

    asyncio.run(go())


def _cal(m: EmailMessage) -> str:
    return next(p.get_content() for p in m.walk() if p.get_content_type() == "text/calendar")


def _letter() -> bytes:
    body = ("Please add this\n\n---------- Forwarded message ---------\nFrom: Office <office@school.sch.uk>\nDate: Fri, 11 Dec 2026 at 09:15\n"
            "Subject: Year 6 trip\nTo: <a@example.test>\n\nDear parents,\nYear 6 visit the museum on Friday 9 January, 9am-3pm.\n"
            "Please return the consent form by 6 January.\nPay here: https://www.parentpay.com/x\n")  # fmt: skip
    return bytes(_outer(body))


def test_an_email_from_a_permitted_person_becomes_proposals_and_others_are_set_aside(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import mailbox
    from app.modules.inbox import pipeline as P
    from app.people import mail

    told: list[tuple[str, str, str | None]] = []
    sent: list[EmailMessage] = []

    async def tell(engine: Any, key: str, title: str, body: str, person: str | None) -> None:
        told.append((key, body, person))

    async def send(cfg: dict[str, Any], pw: str, m: EmailMessage) -> None:
        sent.append(m)

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(mailbox, "send", send)
    monkeypatch.setattr(P, "key_value", lambda name: "app-pw" if name == P.MAILBOX_KEY else "")

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await mail.add(conn, PA, "a@example.test")
                await mail.set_permission(conn, PA, True)
            await P.save_settings(engine, {**P.DEFAULTS, "enabled": True, "address": "family@example.test", "aliases": {"Year 6": PB}})
            stranger = bytes(_outer("Win a prize", subject="Prize", sender="x@spam.example"))
            r = await P.collect(engine, fetched={"uidvalidity": 7, "messages": [(1, _letter(), None), (2, stranger, None)]})
            assert r == {"admitted": 1, "quarantined": 1, "more": False}
            again = await P.collect(engine, fetched={"uidvalidity": 7, "messages": [(1, _letter(), None)]})
            assert again["admitted"] == 0  # each message once
            async with engine.connect() as conn:
                q = (await conn.execute(text("SELECT body_text, raw, why FROM inbox_message WHERE status = 'quarantined'"))).one()
                m = (await conn.execute(text("SELECT * FROM inbox_message WHERE status = 'read'"))).mappings().one()
                props = [dict(x) for x in (await conn.execute(text("SELECT * FROM inbox_proposal ORDER BY id"))).mappings()]
                state = (await conn.execute(text("SELECT value FROM app_setting WHERE key = 'inbox.state'"))).scalar()
            assert q[0] is None and q[1] is None and "not from an address allowed" in q[2]  # never read, never kept
            async with engine.connect() as conn:
                qid = (await conn.execute(text("SELECT id FROM inbox_message WHERE status = 'quarantined'"))).scalar()
            n_told = len(told)
            got = await P.approve(engine, qid, PA, raw=stranger)  # read by hand: vouched for, no receipt to anyone
            async with engine.connect() as conn:
                r2 = (await conn.execute(text("SELECT uid, person_id, why, status FROM inbox_message WHERE id = :i"), {"i": got["id"]})).one()
            assert r2[0] == 2 and str(r2[1]) == PA and r2[2].startswith("read by hand") and r2[3] != "quarantined"
            assert not any(k.startswith("inbox:got:") for k, _, _ in told[n_told:])
            with pytest.raises(LookupError):
                await P.approve(engine, qid, PA, raw=stranger)
            assert (m["orig_from"], m["category"], m["model"]) == ("office@school.sch.uk", "school", "rules")
            assert state["last"]["INBOX"] == [7, 2]
            kinds = [(p["kind"], p["data"].get("date") or p["data"].get("due")) for p in props]
            assert ("event", "2027-01-09") in kinds and ("action", "2027-01-06") in kinds
            assert any(p["data"].get("link") == "https://www.parentpay.com/x" for p in props)
            ev = next(p for p in props if p["kind"] == "event")
            assert ev["people"] == [PB]  # "Year 6" means Person B
            assert told[0][0].startswith("inbox:got:") and told[0][2] == PA and "Year 6 trip" in told[0][1]
            assert told[1][0].startswith("inbox:read:") and "to review" in told[1][1]

            # accept the event: an invitation to Person B's address (none yet: so only the shared address) ...
            async with engine.begin() as conn:
                await mail.add(conn, PB, "b@example.test")
            out = await P.accept(engine, ev["id"], PA)
            assert out["sent"]["ok"] and out["sent"]["to"] == ["b@example.test", "family@example.test"]
            assert "METHOD:REQUEST" in _cal(sent[0]) and sent[0]["From"] == "Home and life <family@example.test>"
            # ... and a later email moving the date proposes the change, which updates the same event
            moved = _letter().replace(b"Friday 9 January", b"Friday 16 January")
            await P.collect(engine, fetched={"uidvalidity": 7, "messages": [(3, moved, None)]})
            async with engine.connect() as conn:
                change = (await conn.execute(text("SELECT id, data FROM inbox_proposal WHERE replaces = :r"), {"r": ev["id"]})).one()
            assert change[1]["change_of"] == "2027-01-09" and change[1]["date"] == "2027-01-16"
            await P.accept(engine, change[0], PA)
            first, second = (await P.proposal(engine, ev["id"])), (await P.proposal(engine, change[0]))
            assert first["state"] == "replaced" and second["event_uid"] == first["event_uid"] and second["sequence"] == 1
            assert "SEQUENCE:1" in _cal(sent[1])

            # a thing to do, accepted, joins Home and life
            act = next(p for p in props if p["kind"] == "action" and p["data"].get("due") == "2027-01-06")
            await P.accept(engine, act["id"], PA)
            due = await P.household_due(engine)
            assert [(d["key"], d["due"], d["area"]) for d in due] == [(f"p{act['id']}", "2027-01-06", "family")]
            # taken back: the event's invitation is cancelled
            await P.cancel(engine, change[0], PA)
            assert "METHOD:CANCEL" in _cal(sent[-1])
            async with engine.connect() as conn:
                log_ = (await conn.execute(text("SELECT method, ok FROM inbox_sent ORDER BY id"))).all()
            assert [tuple(x) for x in log_] == [("REQUEST", True), ("REQUEST", True), ("CANCEL", True)]
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_a_sender_set_to_act_by_itself_has_events_accepted(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import mailbox
    from app.modules.inbox import pipeline as P
    from app.people import mail

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def send(cfg: dict[str, Any], pw: str, m: EmailMessage) -> None:
        return None

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(mailbox, "send", send)
    monkeypatch.setattr(P, "key_value", lambda name: "app-pw" if name == P.MAILBOX_KEY else "")

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await mail.add(conn, PA, "a@example.test")
                await mail.set_permission(conn, PA, True)
            await P.save_settings(engine, {**P.DEFAULTS, "enabled": True, "address": "family@example.test", "auto": {"school": True}})
            await P.collect(engine, fetched={"uidvalidity": 1, "messages": [(1, _letter(), None)]})
            async with engine.connect() as conn:
                rows = (await conn.execute(text("SELECT kind, state, via FROM inbox_proposal"))).all()
            assert {(k, s, v) for k, s, v in rows if k == "event"} == {("event", "accepted", "auto")}
            assert all(s == "accepted" for k, s, _ in rows if k in ("event", "action"))
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_the_inbox_api_lists_labels_and_accepts(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import pipeline as P
    from app.people import mail

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def current(request: Any) -> Any:
        return people.Person(PA, "Person A", "admin")

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(people, "current_person", current)
    monkeypatch.setattr(P, "key_value", lambda name: "")

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await mail.add(conn, PA, "a@example.test")
                await mail.set_permission(conn, PA, True)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                st = (await c.get("/v1/inbox/settings")).json()
                assert st["ai"]["kind"] == "none" and st["keys"]["app_password"] is False
                body = {**{k: v for k, v in st.items() if k != "keys"}, "address": "Family@Example.test", "aliases": {"Year 6": PB, "x": "nobody"},
                        "link_sites": ["https://news.example/"], "ai": {"kind": "anthropic", "model": ""}}  # fmt: skip
                saved = (await c.put("/v1/inbox/settings", json=body)).json()
                assert saved["address"] == "family@example.test" and saved["aliases"] == {"Year 6": PB} and saved["link_sites"] == ["news.example"]
                assert saved["ai"]["hosted"] is True and saved["ai"]["hosted_ok"] is False
                assert (await c.post("/v1/inbox/model/test")).status_code == 502  # no consent, no key: never sent
                await P.save_settings(engine, {**saved, "ai": {**saved["ai"], "kind": "none"}})
                await P.collect(engine, fetched={"uidvalidity": 1, "messages": [(1, _letter(), None)]})
                d = (await c.get("/v1/inbox")).json()
                assert d["senders"] == ["Person A"] and len(d["messages"]) == 1 and d["waiting"] >= 2
                m = d["messages"][0]
                one = (await c.get(f"/v1/inbox/messages/{m['id']}")).json()
                assert one["orig_from"] == "office@school.sch.uk" and "museum" in one["body_text"]
                lab = (await c.post(f"/v1/inbox/messages/{m['id']}/label", json={"category": "activities"})).json()
                assert lab == {"rule": "school.sch.uk", "category": "activities"}
                assert (await c.get("/v1/inbox/rules")).json()["rules"][0]["match"] == "school.sch.uk"
                act = next(p for p in m["proposals"] if p["kind"] == "action")
                bad = await c.post(f"/v1/inbox/proposals/{act['id']}/accept", json={"data": {"due": "soon"}})
                assert bad.status_code == 422
                ok = await c.post(f"/v1/inbox/proposals/{act['id']}/accept", json={"data": {"due": "2027-01-07"}, "people": [PA]})
                assert ok.status_code == 200
                assert (await c.post(f"/v1/inbox/proposals/{act['id']}/accept")).status_code == 409
                cal = (await c.get("/v1/inbox/calendar?days=180")).json()
                assert cal["feed"] is False
                assert (await c.get(f"/v1/inbox/messages/{m['id']}/attachments/0")).status_code == 404
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_the_bundled_ollama_is_used_until_another_model_is_chosen(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import pipeline as P

    monkeypatch.setattr(P, "get_settings", lambda: SimpleNamespace(ollama_url="http://ollama:11434", ollama_model="qwen2.5:7b", local_tz="Europe/London"))

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            st = await P.settings(engine)
            assert (st["ai"]["kind"], st["ai"]["model"]) == ("ollama", "qwen2.5:7b")
            await P.save_settings(engine, {**st, "ai": {**st["ai"], "kind": "anthropic"}})
            assert (await P.settings(engine))["ai"]["kind"] == "anthropic"  # a choice, once made, is kept
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_a_pasted_email_is_read_and_each_can_be_processed_added_or_removed(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import base64

    import httpx
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import mailbox
    from app.modules.inbox import pipeline as P
    from app.people import mail

    sent: list[EmailMessage] = []

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def send(cfg: dict[str, Any], pw: str, m: EmailMessage) -> None:
        sent.append(m)

    async def current(request: Any) -> Any:
        return people.Person(PA, "Person A", "admin")

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(mailbox, "send", send)
    monkeypatch.setattr(people, "current_person", current)
    monkeypatch.setattr(P, "key_value", lambda name: "app-pw" if name == P.MAILBOX_KEY else "")

    copied = ("From: Office <office@school.sch.uk>\nSent: Friday, December 11, 2026 9:15 AM\nTo: Person A\n"
              "Subject: Year 6 trip\n\nDear parents,\nYear 6 visit the museum on Friday 9 January, 9am-3pm.\n"
              "Please return the consent form by 6 January.\n")  # fmt: skip

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await mail.add(conn, PA, "a@example.test")
            await P.save_settings(engine, {**P.DEFAULTS, "address": "family@example.test", "default_invitees": [PA]})
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                assert (await c.post("/v1/inbox/paste", json={"text": "  "})).status_code == 422
                r = await c.post("/v1/inbox/paste", json={"text": copied})
                assert r.status_code == 201 and r.json()["status"] == "reading"
                eml = base64.b64encode(_letter()).decode()
                assert (await c.post("/v1/inbox/paste", json={"eml": eml})).status_code == 201
                assert (await c.post("/v1/inbox/paste", json={"eml": "not base64!"})).status_code == 422
                d = (await c.get("/v1/inbox")).json()
                pasted = [m for m in d["messages"] if m["pasted"]]
                assert len(pasted) == 2 and all(m["person_id"] == PA for m in pasted)
                first = next(m for m in pasted if m["subject"] != "Fwd: Year 6 trip")
                assert first["orig_from"] == "office@school.sch.uk" and first["orig_subject"] == "Year 6 trip" and first["category"] == "school"
                waiting = [p for p in first["proposals"] if p["state"] == "proposed"]
                assert waiting
                # process again: the undecided suggestions are replaced, not doubled
                assert (await c.post(f"/v1/inbox/messages/{first['id']}/process")).status_code == 200
                again = next(m for m in (await c.get("/v1/inbox")).json()["messages"] if m["id"] == first["id"])
                assert len([p for p in again["proposals"] if p["state"] == "proposed"]) == len(waiting)
                # add all: every suggestion accepted; the event invited
                added = (await c.post(f"/v1/inbox/messages/{first['id']}/add")).json()
                assert len(added["added"]) == len(waiting) and not added["not_added"] and sent
                # remove: the email goes, what was added stays
                gone = (await c.delete(f"/v1/inbox/messages/{first['id']}")).json()
                assert gone["kept_accepted"] == len(waiting)
                assert all(m["id"] != first["id"] for m in (await c.get("/v1/inbox")).json()["messages"])
                assert any(x["key"].startswith("p") for x in await P.household_due(engine))
                other = next(m for m in pasted if m["id"] != first["id"])
                assert (await c.delete(f"/v1/inbox/messages/{other['id']}")).json() == {"removed": True, "kept_accepted": 0}
                assert (await c.delete(f"/v1/inbox/messages/{other['id']}")).status_code == 404
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_pasted_text_without_headers_has_no_made_up_sender() -> None:
    from app.modules.inbox import pipeline as P

    msg, _ = P.pasted_message("Non-uniform day on Friday 18 December, bring £1.")
    u = unwrap.unwrap(msg)
    assert u.from_addr.endswith("@inbox.invalid")  # replaced by nothing when it is stored
    whole, raw = P.pasted_message("", raw=_letter())
    assert unwrap.unwrap(whole).from_addr == "office@school.sch.uk" and raw == _letter()


@pytest.mark.skipif(not docs.available()["pdftotext"], reason="needs poppler-utils")
def test_dropped_files_are_read_together_with_the_pasted_text(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import base64

    import httpx
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import pipeline as P

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def current(request: Any) -> Any:
        return people.Person(PA, "Person A", "admin")

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(people, "current_person", current)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, P.DEFAULTS)
            pdf = base64.b64encode(_pdf("Sports day on Friday 3 July 2026, bring a water bottle")).decode()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                r = await c.post("/v1/inbox/paste", json={"text": "From the school bag", "files": [{"name": "letter.pdf", "type": "application/pdf", "data": pdf}]})
                assert r.status_code == 201
                too_many = [{"name": f"{i}.txt", "type": "text/plain", "data": base64.b64encode(b"x").decode()} for i in range(11)]
                assert (await c.post("/v1/inbox/paste", json={"files": too_many})).status_code == 422
                one = (await c.get(f"/v1/inbox/messages/{r.json()['id']}")).json()
                assert one["parts"][0]["name"] == "letter.pdf" and "Sports day" in one["parts"][0]["text"]
                assert one["orig_from"] == "" and "From the school bag" in one["body_text"]
                d = (await c.get("/v1/inbox")).json()
                assert any(p["data"].get("date") == "2026-07-03" for m in d["messages"] for p in m["proposals"])
        finally:
            await engine.dispose()

    asyncio.run(go())


# --- optional requests: a decision, then reminders only for what was agreed -------------------------------------------

FUNDRAISER = """Help raise funds with a local estate agent!
no-reply@mail.arbor-education.com on behalf of Example School<office@school.example>
You
Dear Parents and Carers,

The estate agent will donate £15 for every board displayed outside a family home.

Simply say 'yes' to displaying a board outside your home for a few weeks.

Click here to opt in by completing this short form:
https://bit.ly/abc123

Please also spread the word to family and friends.

Our first boards for the minibus fundraiser will be displayed early 2027.

A second campaign will take place in July to support the whole-school production.
"""


def test_a_copied_email_without_from_lines_still_has_its_sender() -> None:
    from app.modules.inbox import pipeline as P

    msg, _ = P.pasted_message(FUNDRAISER)
    u = unwrap.unwrap(msg)
    assert (u.from_addr, u.from_name, u.subject) == ("office@school.example", "Example School", "Help raise funds with a local estate agent!")
    assert msg["X-WA-Via"] == "no-reply@mail.arbor-education.com" and u.text.startswith("Dear Parents")
    head, rest = unwrap.copied_head("Trip letter\nInbox\n\nOffice <office@school.sch.uk>\nWed, 10 Dec, 09:15 (6 days ago)\nto me\n\nDear parents")  # type: ignore[misc]
    assert head["address"] == "office@school.sch.uk" and head["date"] == "Wed, 10 Dec, 09:15" and rest == "Dear parents"
    assert unwrap.copied_head("Dear all,\nplease see below.") is None


def test_shortened_links_are_never_opened_and_rough_dates_are_read() -> None:
    lk = links.sort("https://bit.ly/abc123", "office@school.example", ["bit.ly"])
    assert lk["how"] == "open-yourself" and lk.get("short")
    got = [(v.day, v.label) for v in D.vague("displayed early 2027, again in July, not may", date(2026, 12, 16))]
    assert got == [(date(2027, 1, 1), "early 2027"), (date(2027, 7, 1), "in July")]


def test_an_optional_request_is_one_decision_and_its_tasks_fold_into_it() -> None:
    from app.modules.inbox import pipeline as P

    msg, _ = P.pasted_message(FUNDRAISER)
    u = unwrap.unwrap(msg)
    found_links = [links.sort(x, u.from_addr, []) for x in links.found(u.text, [])]
    d = extract.decisions_by_rules(u.text, u.subject, found_links, date(2026, 12, 16))
    assert len(d) == 1 and d[0]["link"] == "https://bit.ly/abc123"
    assert [o["when"] for o in d[0]["options"]] == ["2027-01-01", "2027-07-01"]
    model = {"events": [], "orders": [], "decisions": [], "info": "fundraising",
             "actions": [{"what": "Complete the opt-in form", "link": "https://bit.ly/abc123"}, {"what": "Spread the word to family"},
                         {"what": "Return the trip form", "due": "2027-01-06"}]}  # fmt: skip
    merged = extract.merge(model, [], [], d)
    assert [a["what"] for a in merged["actions"]] == ["Return the trip form"] and merged["decisions"] == d
    assert extract.decisions_by_rules("Pay on ParentPay by 6 January", "Trip", [links.sort("https://www.parentpay.com/x", "", [])], date(2026, 12, 16)) == []


def test_a_decision_makes_reminders_only_for_what_was_agreed(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import pipeline as P

    async def tell(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(P, "_tell", tell)

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, P.DEFAULTS)
            r = await P.paste(engine, PA, FUNDRAISER)
            async with engine.connect() as conn:
                m = (await conn.execute(text("SELECT category, orig_from FROM inbox_message WHERE id = :i"), {"i": r["id"]})).one()
                props = [dict(x) for x in (await conn.execute(text("SELECT id, kind, data FROM inbox_proposal WHERE message_id = :i"), {"i": r["id"]})).mappings()]
            assert tuple(m) == ("school", "office@school.example")  # sent through Arbor: a school
            assert [p["kind"] for p in props] == ["decision"]
            dec = props[0]
            with pytest.raises(ValueError):
                await P.accept(engine, dec["id"], PA)  # a decision is answered, not accepted
            out = await P.decide(engine, dec["id"], PA, True, chosen=[0])  # the minibus boards only, not July's
            assert out["decision"] == "yes" and out["chosen"] == [0] and len(out["reminders"]) == 1
            due = [x for x in await P.household_due(engine) if x["key"] == f"p{out['reminders'][0]}"]
            assert due and due[0]["due"] == "2027-01-01" and due[0]["lead_days"] == 14 and "early 2027" in due[0]["title"]
            with pytest.raises(ValueError):
                await P.decide(engine, dec["id"], PA, False)
            # the same request again later: the page shows what was decided before
            r2 = await P.paste(engine, PA, FUNDRAISER)
            async with engine.connect() as conn:
                again = (await conn.execute(text("SELECT data FROM inbox_proposal WHERE message_id = :i AND kind = 'decision'"), {"i": r2["id"]})).scalar()
            assert again["earlier"]["decision"] == "yes" and again["earlier"]["chosen"] == [0]
            no = await P.decide(engine, (await _decision_id(engine, r2["id"])), PA, False)
            assert no == {"decision": "no", "chosen": [], "reminders": []}
        finally:
            await engine.dispose()

    asyncio.run(go())


async def _decision_id(engine: Any, mid: int) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text("SELECT id FROM inbox_proposal WHERE message_id = :i AND kind = 'decision'"), {"i": mid})).scalar())


def test_what_an_email_is_comes_from_a_word_of_the_senders() -> None:
    from email.message import EmailMessage

    from app.modules.inbox import kinds

    m = EmailMessage()
    m["To"] = "Family <family@example.test>"
    assert kinds.of_email(m, "Recipe: Fox sauce", "") == ("recipe", "Fox sauce")
    assert kinds.of_email(m, "archive: Fwd: boiler certificate", "") == ("archive", "Fwd: boiler certificate")
    assert kinds.of_email(m, "Keep", "")[0] == "archive" and kinds.of_email(m, "certificate: MOT", "")[0] == "archive"
    assert kinds.of_email(m, "Fwd: Recipe for success", "")[0] == "post"  # a word in what is forwarded is not yours
    assert kinds.of_email(m, "Fwd: Bake sale", "recipe\n\nfor the weekend")[0] == "recipe"  # the first line of your note
    assert kinds.of_email(m, "Fwd: Bake sale", "recipe for the weekend")[0] == "post"
    m.replace_header("To", "family+archive@example.test")
    assert kinds.of_email(m, "Fwd: boiler", "")[0] == "archive"


def test_something_to_archive_is_only_filed(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import pipeline as P

    async def tell(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(P, "_tell", tell)

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            note = "From: Office <office@school.sch.uk>\nSubject: Year 6 trip\n\nYear 6 visit the museum on Friday 9 January, 9am-3pm.\nPlease return the consent form by 6 January."
            post = await P.paste(engine, PA, note)
            kept = await P.paste(engine, PA, note, kind="archive")
            async with engine.connect() as conn:
                count = lambda mid: conn.execute(text("SELECT count(*) FROM inbox_proposal WHERE message_id = :i AND kind <> 'file'"), {"i": mid})
                assert (await count(post["id"])).scalar() > 0
                assert (await count(kept["id"])).scalar() == 0  # no events or things to do from something kept
                assert (await conn.execute(text("SELECT kind FROM inbox_message WHERE id = :i"), {"i": kept["id"]})).scalar() == "archive"
            # changed back to post: read again, and its events found
            assert (await P.set_kind(engine, kept["id"], "post"))["kind"] == "post"
            async with engine.connect() as conn:
                assert (await count(kept["id"])).scalar() > 0
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_an_apple_invitation_read_by_hand_gives_its_event_and_nothing_from_the_small_print(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import pipeline as P

    async def tell(*a: Any) -> None:
        return None

    async def ask(*a: Any, **k: Any) -> Any:
        raise AssertionError("the model is not needed for an invitation")

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(P.llm, "ask", ask)
    m = EmailMessage()
    m["From"], m["Subject"] = "Person A <noreply@email.apple.com>", "Person A invited you to Swimming"
    m["Authentication-Results"] = "mx.google.com; dkim=pass header.i=@email.apple.com"
    m.set_content("Person A invited you to Swimming.\nPlease accept or decline by 9 January: https://www.icloud.com/calendar/x\nIf you would like to, read our privacy update.")
    m.add_attachment(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1\r\nSUMMARY:Swimming\r\nDTSTART:20270116T100000Z\r\nDTEND:20270116T110000Z\r\n"
                     b"ORGANIZER;CN=Person A:mailto:2_gezd@imip.me.com\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n", maintype="text", subtype="calendar", filename="i.ics")  # fmt: skip

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            st = {**P.DEFAULTS, "enabled": True, "address": "family@example.test"}
            await P.save_settings(engine, {**st, "ai": {**st["ai"], "kind": "ollama", "url": "http://ollama.test:11434"}})
            assert (await P.collect(engine, fetched={"uidvalidity": 7, "messages": [(1, bytes(m), None)]}))["quarantined"] == 1
            async with engine.connect() as conn:
                mid, why = (await conn.execute(text("SELECT id, why FROM inbox_message"))).one()
            assert "2_gezd@imip.me.com" in why
            new = await P.approve(engine, mid, PA, raw=bytes(m))
            await P.read_one(engine, new["id"])
            async with engine.connect() as conn:
                got = (await conn.execute(text("SELECT kind, data->>'what' FROM inbox_proposal"))).all()
                left = (await conn.execute(text("SELECT count(*) FROM inbox_message WHERE status = 'quarantined'"))).scalar()
            assert [tuple(x) for x in got] == [("event", "Swimming")] and left == 0
        finally:
            await engine.dispose()

    asyncio.run(go())
