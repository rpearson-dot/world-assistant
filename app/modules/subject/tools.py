"""The assistant's tool for this module: "tell me about ..."."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _props


async def tell_me_about_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.subject.subject import candidates, get_graph

    what = str(args.get("what") or "").strip()
    sid = str(args.get("id") or "").strip()
    if len(what) < 2 and not sid:
        raise ToolError("Tell you about what? A place, an organisation or a public figure.")
    if not sid:
        cands = await candidates(request, what)
        if not cands:
            raise ToolError(f"Nothing matched {what!r}.")
        top = [c for c in cands if c["label"].lower() == what.lower()]
        if len(top) != 1 and len(cands) > 1:
            lines = "; ".join(
                f"{c['label']} ({c['kind']}, {c['source']}{', ' + c['detail'] if c['detail'] else ''}; id {c['id']})"
                for c in cands[:8]
            )
            return {
                "text": f"Which do you mean? {lines}. Ask again with one of these ids.",
                "data": {"candidates": cands[:8]},
            }
        sid = (top or cands)[0]["id"]
    try:
        d = await get_graph(request, sid)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    if args.get("report"):
        from app.modules.subject import report

        r = report.build(d)
        return {"text": r["markdown"], "data": {"id": d["id"], "kind": d["kind"], "name": d["name"], "report": "/subject/report?id=" + d["id"]}}
    return {"text": d["text"], "data": {"id": d["id"], "kind": d["kind"], "name": d["name"],
            "findings": [{k: f[k] for k in ("source", "title", "text")} | {"confidence": (f.get("conf") or {}).get("level")} for f in d["findings"][:12]]}}  # fmt: skip


async def check_email_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.subject.email_check import check

    raw = str(args.get("message") or "")
    if len(raw) < 10:
        raise ToolError("Paste the email with its headers (\"Show original\" in Gmail, \"View source\" in Outlook).")
    try:
        d = await check(raw)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    lines = [d["words"] + "."] + [("✓ " if c["good"] else "✗ " if c["good"] is False else "· ") + c["title"] + ". " + c["text"] for c in d["checks"]]
    return {"text": "\n".join(lines + [d["note"]]), "data": d}


TOOLS = [
    Tool(
        "tell_me_about",
        "Tell me about a place, an organisation (company or charity: for a company also where its shares trade, its group from the LEI "
        "register and a delayed share price), a public figure, a book, film or game, or a website (a domain: whether it is the official "
        "website of who it claims to be, who registered it, its email and hosting, how well its email is protected, the other sites tied to it): what the registers, the press, official feeds "
        "and social chatter say, each with how far to trust it. Public figures only from Wikipedia, Wikidata and UK Parliament, and no "
        "private individuals. With report=true, the whole answer as a summary report (Markdown), grouped by source.",
        {
            "type": "object",
            "properties": _props(
                what=("string", "the subject in words, e.g. London Bridge or a company name"),
                id=("string", "an exact subject id from an earlier answer, to settle which one"),
                report=("boolean", "the whole answer as a summary report, grouped by source, with confidence and links"),
            ),
        },
        tell_me_about_tool,
        title="Tell me about",
        summary="Background on a place, organisation, public figure or website, with confidence on each finding",
        phrases=("tell me about {what}", "what do we know about {what}", "who is behind {what}"),
    ),
    Tool(
        "check_email",
        "Check whether an email really came from who it says: give the whole message with its headers (Gmail's \"Show original\", "
        "Outlook's \"View source\"). Its DKIM signatures are verified against the sender's DNS, and the receiving mail provider's own "
        "DKIM, SPF and DMARC results are read; warns when replies go elsewhere or the sender's name shows another address. Nothing is kept.",
        {"type": "object", "properties": _props(message=("string", "the whole email as text, headers first")), "required": ["message"]},
        check_email_tool,
        title="Check an email",
        summary="Whether a pasted email really came from the domain it claims",
        phrases=("is this email genuine", "check this email", "did this email really come from them"),
    ),
]
