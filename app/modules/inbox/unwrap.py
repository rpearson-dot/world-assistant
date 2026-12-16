"""Unwrapping a forwarded email: who first sent it, when, its subject, its text and its attachments, and the note the
forwarder typed above it.

A forward arrives in one of two shapes. Forwarded as an attachment (Gmail's and Outlook's "Forward as attachment"), the
original is a message/rfc822 part, whole. Forwarded inline (the ordinary Forward button, and the only kind on an iPhone),
the original sits in the body under a block of headers that the forwarder's mail app wrote:

    ---------- Forwarded message ---------          (Gmail)
    Begin forwarded message:                        (Apple Mail)
    -----Original Message----- / From: … Sent: …     (Outlook)
    ----- Forwarded Message -----                   (Yahoo)

A forward of a forward is unwrapped to the innermost. When no block is found, the email is treated as the original (someone
wrote it themselves, or a mail app wrote something unrecognised) and the model step reads the whole of it.
"""

from __future__ import annotations

import html as H
import re
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage, Message
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, ClassVar

MAX_DEPTH = 5
MARKERS = re.compile(
    r"^[ \t]*(?:-{2,}\s*Forwarded message\s*-{2,}|Begin forwarded message:|-{2,}\s*Original Message\s*-{2,}|"
    r"-{2,}\s*Forwarded Message\s*-{2,}|_{10,})[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
HEADER = re.compile(r"^\s*\*?(From|Sent|Date|To|Cc|Subject|Reply-To)\*?\s*:\s*(.*)$", re.IGNORECASE)
ANGLE = re.compile(r"<([^<>\s]+@[^<>\s]+)>|\[mailto:([^\]\s]+)\]|\b([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})\b", re.IGNORECASE)


@dataclass
class Attachment:
    name: str
    ctype: str
    data: bytes


@dataclass
class Unwrapped:
    from_addr: str = ""
    from_name: str = ""
    date: datetime | None = None
    subject: str = ""
    text: str = ""
    html_links: list[str] = field(default_factory=list)
    note: str = ""  # what the forwarder wrote above the forward
    forwarded: bool = False
    how: str = "not a forward"
    attachments: list[Attachment] = field(default_factory=list)


class _Text(HTMLParser):
    """An HTML body as readable text, with the addresses of its links."""

    BLOCK: ClassVar[set[str]] = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote", "section", "article", "ul", "ol", "hr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.links: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "head", "title"):
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith(("http://", "https://")):
                self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head", "title") and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.out.append(data)


def html_text(html: str) -> tuple[str, list[str]]:
    p = _Text()
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001, S110 - broken markup: what was read so far
        pass
    t = H.unescape("".join(p.out))
    t = re.sub(r"[ \t ]+", " ", t)
    t = re.sub(r"\n\s*\n\s*\n+", "\n\n", t)
    return t.strip(), p.links


def _body(msg: Message) -> tuple[str, list[str]]:
    """The message's own text (plain if it has it, else its HTML as text) and the links in its HTML."""
    plain = html = None
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        if part.get_content_type() == "message/rfc822":
            break
        if part.get_filename() or (part.get("Content-Disposition") or "").lower().startswith("attachment"):
            continue
        if part.get_content_type() == "text/plain" and plain is None:
            plain = _decode(part)
        elif part.get_content_type() == "text/html" and html is None:
            html = _decode(part)
    links: list[str] = []
    if html is not None:
        t, links = html_text(html)
        if plain is None or not plain.strip():
            plain = t
    return (plain or "").replace("\r\n", "\n").strip(), links


def _decode(part: Message) -> str:
    try:
        return str(part.get_content())  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - an odd charset: bytes as best we can
        raw = part.get_payload(decode=True) or b""
        return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)


def _attachments(msg: Message) -> tuple[list[Attachment], list[Message]]:
    """Files attached, and any whole messages attached (forwarded as attachments), not looking inside those."""
    files: list[Attachment] = []
    inner: list[Message] = []

    def walk(part: Message) -> None:
        ct = part.get_content_type()
        if ct == "message/rfc822":
            payload = part.get_payload()
            if isinstance(payload, list) and payload:
                inner.append(payload[0])
            return
        if part.is_multipart():
            for sub in part.get_payload():  # type: ignore[union-attr]
                walk(sub)
            return
        name = part.get_filename()
        if name or ct in ("text/calendar", "application/ics", "application/pdf"):
            data = part.get_payload(decode=True)
            if isinstance(data, bytes) and data:
                files.append(Attachment(str(name or ("invite.ics" if "calendar" in ct or "ics" in ct else "file")), ct, data))

    walk(msg)
    return files, inner


def address(value: str) -> tuple[str, str]:
    """(address, name) from a From header or a forwarded header line ("Name <a@b>", "a@b", "Name [mailto:a@b]")."""
    value = (value or "").strip()
    m = ANGLE.search(value)
    if m:
        addr = next(g for g in m.groups() if g)
        name = value[: m.start()].strip().strip('"').strip()
        return addr.lower(), name
    pairs = getaddresses([value])
    if pairs and "@" in pairs[0][1]:
        return pairs[0][1].lower(), pairs[0][0]
    return "", value


def when(value: str) -> datetime | None:
    """A forwarded Date or Sent line: RFC 2822 when it is, else the usual mail apps' forms (in the household's time zone)."""
    v = re.sub(r"\s+", " ", (value or "").replace(" at ", " ")).strip().rstrip(".")
    try:
        d = parsedate_to_datetime(v)
        if d is not None:
            return d if d.tzinfo is not None else d.replace(tzinfo=_local())
    except (TypeError, ValueError, IndexError):
        pass
    v = re.sub(r"\b(GMT|BST|UTC)\b.*$", "", v).strip()
    v = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", v)
    for fmt in ("%a, %d %b %Y %H:%M", "%a, %b %d, %Y %H:%M", "%d %B %Y %H:%M:%S", "%d %B %Y %H:%M", "%A, %B %d, %Y %I:%M %p",
                "%A, %d %B %Y %H:%M", "%A, %d %B %Y %I:%M %p", "%A, %B %d, %Y, %I:%M %p", "%a, %d %b %Y %I:%M %p", "%d/%m/%Y %H:%M",
                "%A, %d %B %Y, %H:%M", "%A %d %B %Y %H:%M", "%a %d %b %Y %H:%M", "%d %b %Y %H:%M", "%A, %B %d, %Y %H:%M"):  # fmt: skip
        try:
            return datetime.strptime(v, fmt).replace(tzinfo=_local())  # a time as written: the household's
        except ValueError:
            continue
    return None


def _local() -> Any:
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    return ZoneInfo(get_settings().local_tz)


def _inline(text: str) -> tuple[str, dict[str, str], str] | None:
    """(note above, forwarded headers, body below) for the first forwarded block in the text, or None."""
    lines = text.split("\n")
    starts: list[tuple[int, int]] = []  # (line of the marker or header block, first header line)
    for m in MARKERS.finditer(text):
        n = text[: m.start()].count("\n")
        starts.append((n, n + 1))
    for i, line in enumerate(lines):  # a bare header block: "From: …" with a Subject within the next few lines
        if re.match(r"^\s*>?\s*\*?From\*?\s*:", line, re.IGNORECASE) and any(
            re.match(r"^\s*>?\s*\*?Subject\*?\s*:", nl, re.IGNORECASE) for nl in lines[i + 1 : i + 7]
        ):
            starts.append((i, i))
    for start, first in sorted(starts):
        got = _block(lines, start, first)
        if got is not None:
            return got
    return None


def _block(lines: list[str], start: int, first: int) -> tuple[str, dict[str, str], str] | None:
    heads: dict[str, str] = {}
    i = first
    while i < len(lines) and not lines[i].strip().lstrip(">").strip():  # blank lines between the marker and the headers
        i += 1
    while i < len(lines):
        hm = HEADER.match(re.sub(r"^\s*>\s?", "", lines[i]))
        if not hm:
            if heads and lines[i].strip() and "subject" not in heads and not HEADER.match(lines[i]):
                heads[list(heads)[-1]] += " " + lines[i].strip()  # a long header wrapped onto the next line
                i += 1
                continue
            break
        heads[hm.group(1).lower()] = hm.group(2).strip()
        i += 1
    if "from" not in heads:
        return None
    body = "\n".join(_unquote(lines[i:])).strip()
    return "\n".join(lines[:start]).strip(), heads, body


def _unquote(lines: list[str]) -> list[str]:
    """Lines quoted with "> " (some apps quote the whole forward) without the quoting."""
    quoted = [ln for ln in lines if ln.strip()]
    if quoted and all(ln.lstrip().startswith(">") for ln in quoted):
        return [re.sub(r"^\s*>\s?", "", ln) for ln in lines]
    return lines


def unwrap(msg: EmailMessage | Message) -> Unwrapped:
    """The original email inside `msg` (the forward as it arrived in the shared mailbox)."""
    text, links = _body(msg)
    files, inner = _attachments(msg)
    frm, name = address(str(msg.get("From") or ""))
    out = Unwrapped(from_addr=frm, from_name=name, date=_header_date(msg), subject=str(msg.get("Subject") or ""), text=text,
                    html_links=links, attachments=files)  # fmt: skip
    note_set = False
    for _ in range(MAX_DEPTH):
        if inner:  # forwarded as an attachment: the original whole
            orig = inner[0]
            if not note_set:
                out.note, note_set = out.text.strip(), True
            t, ln = _body(orig)
            f2, i2 = _attachments(orig)
            a, n = address(str(orig.get("From") or ""))
            out.from_addr, out.from_name, out.date = a, n, _header_date(orig) or out.date
            out.subject, out.text, out.html_links = str(orig.get("Subject") or ""), t, ln or out.html_links
            out.attachments += f2
            out.forwarded, out.how = True, "attached"
            inner = i2
            continue
        got = _inline(out.text)
        if got is None:
            break
        note, heads, body = got
        if not note_set:
            out.note, note_set = note, True
        a, n = address(heads.get("from", ""))
        if not a and not n:
            break
        out.from_addr, out.from_name = a or out.from_addr, n
        out.date = when(heads.get("date") or heads.get("sent") or "") or out.date
        out.subject = heads.get("subject") or out.subject
        out.text = body
        out.forwarded, out.how = True, "inline"
    out.subject = re.sub(r"^\s*((fwd?|fw|re)\s*:\s*)+", "", out.subject, flags=re.IGNORECASE).strip()
    return out


def _header_date(msg: Message) -> datetime | None:
    try:
        return parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
    except (TypeError, ValueError, IndexError):
        return None


def view(u: Unwrapped) -> dict[str, Any]:
    return {"from": u.from_addr, "name": u.from_name, "date": u.date.isoformat() if u.date else None, "subject": u.subject,
            "note": u.note, "how": u.how}  # fmt: skip


_ADDR = re.compile(r"[^\s<>@]{1,64}@[^\s<>@]{1,253}")


def _sender_line(line: str) -> dict[str, str] | None:
    """A reading pane's sender line: "via@x on behalf of Name <addr>", "Name <addr>" or a bare address (string work,
    no backtracking: lines are short and pasted text is untrusted)."""
    if len(line) > 300:
        return None
    via = ""
    if " on behalf of " in line:
        via, line = (x.strip() for x in line.split(" on behalf of ", 1))
        if not _ADDR.fullmatch(via):
            return None
    if line.endswith(">") and "<" in line:
        name, _, addr = line[:-1].rpartition("<")
        name, addr = name.strip().strip('"'), addr.strip()
    elif not via and " " not in line:
        name, addr = "", line
    else:
        return None
    if not _ADDR.fullmatch(addr) or "." not in addr.rsplit("@", 1)[-1] or "@" in name:
        return None
    return {"name": name, "address": addr.lower(), "via": via.lower()}


_RECIPIENT = re.compile(r"^(you|to me|to:.*|to\s.+|cc:.*|me)$", re.IGNORECASE)
_NOISE = re.compile(r"^(inbox|external|\[external\]|important|reply|forward|reply all)$", re.IGNORECASE)


def copied_head(body: str) -> tuple[dict[str, str], str] | None:
    """The top of an email copied from a mail app's reading pane, without From:/Subject: labels:

        Subject line
        no-reply@mail.arbor-education.com on behalf of School <office@school.example>   (Outlook on the web)
        You
        Dear parents, ...

    or Gmail's "Name <address>", a date line and "to me". Returns ({subject, name, address, date}, the rest) or None."""
    lines = body.replace("\r\n", "\n").split("\n")
    seen: list[tuple[int, str]] = [(i, ln.strip()) for i, ln in enumerate(lines[:20]) if ln.strip()][:8]
    for k, (i, ln) in enumerate(seen):
        sender = _sender_line(ln)
        if not sender:
            continue
        before = [x for _, x in seen[:k] if not _NOISE.match(x)]
        if not before or len(before) > 2:
            return None
        head = {"subject": before[0][:300], **sender, "date": ""}
        j = k + 1
        while j < len(seen) and j <= k + 3:
            nxt = seen[j][1]
            if len(nxt) > 120:
                break
            if _RECIPIENT.match(nxt) or _NOISE.match(nxt):
                j += 1
                continue
            if when(re.sub(r"\s*\(.*\)$", "", nxt)) is not None or re.match(r"^(mon|tue|wed|thu|fri|sat|sun)\w*,?\s", nxt, re.IGNORECASE):
                head["date"] = re.sub(r"\s*\(.*\)$", "", nxt)
                j += 1
                continue
            break
        rest = "\n".join(lines[seen[j - 1][0] + 1 :]) if j > 0 else body
        return head, rest.strip()
    return None
