"""The assistant's Cards tool: the birthdays and other days coming up for a card, and whether one is made. It only reads."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import HTTPException, Request

from app import clock
from app.assistant_base import Tool
from app.modules.cards import occasions


async def cards_coming_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.cards.api import _who

    try:
        days = max(1, min(int(args.get("days") or 30), occasions.AHEAD))
    except (TypeError, ValueError):
        raise HTTPException(422, "days: a whole number, up to 62") from None
    rows = await occasions.coming(request.app.state.engine, clock.today(), days, await _who(request))
    if not rows:
        return {"text": f"No cards to make for the next {days} days.", "data": {"coming": []}}
    say = [f"{r['what']}, {date.fromisoformat(r['on_date']):%A %-d %B}" + (" (a card is started)" if r["card"] else "") for r in rows]
    return {"text": "Cards to make: " + "; ".join(say) + ".", "data": {"coming": rows}}


TOOLS: list[Tool] = [
    Tool("cards_coming",
         "Birthdays, anniversaries, weddings and other days coming up that want a card and do not have one printed yet, from dates of birth, the shared calendar "
         "and events accepted from emails and scans. Cards are made and printed on the Cards page.",
         {"type": "object", "properties": {"days": {"type": "integer", "description": "how many days ahead, default 30, at most 62"}}}, cards_coming_tool,
         title="Cards to make", summary="Birthdays and other days coming up that want a card",
         phrases=("whose birthday is coming up", "any cards to make", "what birthdays are there this month")),
]  # fmt: skip
