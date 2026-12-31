"""The assistant's Menus tool: what a menu is and when to start cooking. It only reads."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _props
from app.modules.menus import api as M


async def menu_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    try:
        all_ = (await M.menus(request))["menus"]
        if not all_:
            return {"text": "There are no menus yet. Make one on the Menus page.", "data": {"menus": []}}
        want = str(args.get("menu") or "").strip().lower()
        if not want:
            lines = [f"{m['title']}" + (f", {m['on_date']}" if m["on_date"] else "") + f", for {m['guests']}, {m['dishes']} dish{'es' if m['dishes'] != 1 else ''}" for m in all_[:15]]
            return {"text": "Menus: " + "; ".join(lines) + ".", "data": {"menus": all_[:50]}}
        hits = [m for m in all_ if m["title"].lower() == want] or [m for m in all_ if want in m["title"].lower()]
        if len(hits) != 1:
            raise ToolError("Which menu? " + ", ".join(m["title"] for m in hits[:8]) + "." if hits else "There is no menu with that in its name.")
        m = await M.one(request, hits[0]["id"])
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    courses = [f"{c['label']}: " + ", ".join(d["name"] + (" (side)" if d["side"] else "") for d in c["dishes"]) for c in m["courses"]]
    when = (f" on {m['on_date']}" if m["on_date"] else "") + f", first course at {str(m['serve_at'])[:5]}"
    text = f"{m['title']}{when}, for {m['guests']}.\n" + "\n".join(courses)
    if m["schedule"].get("warnings"):
        text += "\nWatch for: " + "; ".join(str(w) for w in m["schedule"]["warnings"][:5])
    return {"text": text, "data": m}


TOOLS: list[Tool] = [
    Tool("menu",
         "Menus made on the Menus page: with no name, a list of them; with a name, its courses and dishes, the guests and when it is served, with the cooking "
         "schedule in the data.",
         {"type": "object", "properties": _props(menu=("string", "a menu's name, or part of it"))}, menu_tool,
         title="A menu", summary="The menus you have made, or one menu's courses, guests and timing",
         phrases=("what's on the menu for {menu}", "list my menus", "what are we cooking for {menu}")),
]  # fmt: skip
