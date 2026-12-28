"""The assistant's tool for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props


async def best_tariff(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.tariffs.api import RESULT, _get

    async with request.app.state.engine.connect() as conn:
        r = await _get(conn, RESULT)
    if not r:
        return {
            "text": "The tariff comparison has not been worked out yet (Energy → Tariffs).",
            "data": None,
        }
    if r.get("error"):
        return {"text": r["error"], "data": r}
    s = r.get("suggestion")
    if not s:
        return {"text": "No tariff could be priced.", "data": r}
    pair = s["import_name"] + (f" with {s['export_name']}" if s.get("export_name") else "")
    if s.get("already_best"):
        text = f"You're already on the cheapest for your use: {pair}, about £{s['year_pounds']:,} a year."
    else:
        text = f"The cheapest for your use is {pair}, about £{s['year_pounds']:,} a year"
        text += (
            f", £{s['saving_pounds']:,} less than now."
            if s.get("saving_pounds") is not None
            else "."
        )
    text += f" From your readings {r['from']} to {r['to']}, at today's rates."
    parts, plain = s.get("parts"), s.get("without_battery")
    if parts:
        pounds = lambda v: f"{'+' if v >= 0 else '-'}£{abs(v):,}"
        text += (
            f" Where the saving comes from: unit rates {pounds(parts['unit_rates'])}, standing charge "
            f"{pounds(parts['standing_charge'])}, export {pounds(parts['export'])}, the battery model "
            f"{pounds(parts['battery_model'])}."
        )
    if (
        plain
        and not plain.get("already_best")
        and s.get("saving_pounds") is not None
        and plain.get("saving_pounds") is not None
    ):
        text += f" Without the battery model the saving is £{plain['saving_pounds']:,}" + (
            f" (on {plain['import_name']})."
            if plain.get("import_name") != s["import_name"]
            else "."
        )
    elif plain and plain.get("already_best"):
        text += " Without the battery model you are already on the cheapest."
    if parts and parts["battery_model"] > 0:
        text += (
            " The battery model treats your grid readings as the house's need and lets the battery cover any of it, the"
            " car included, which may count your battery's existing shifting twice."
        )
    return {"text": text, "data": s}


async def tariff_verdict(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from fastapi import HTTPException

    from app.modules.tariffs.api import verdict

    try:
        v = await verdict(request, days=90)
    except HTTPException as exc:
        return {"text": str(exc.detail), "data": None}
    pounds = lambda n: f"£{abs(n):,}"
    sv = v["saving"]
    text = (
        f"Moving to {v['new']['name']} from {v['now']['name']}, with the car, hot water and battery re-planned for each tariff "
        f"over {v['days']} days: {'saves' if sv['with_battery'] > 0 else 'costs'} {pounds(sv['with_battery'])} a year "
        f"({pounds(sv['as_used'])} as used, {pounds(sv['car_and_water'])} moving only the car and hot water, "
        f"{pounds(sv['battery_only'])} with only the battery). {v['why']}"
    )
    if v["new"]["exit_fee_pounds"]:
        text += f" Leaving costs {pounds(v['new']['exit_fee_pounds'])}."
    return {"text": text + " " + v["note"], "data": v}


async def bill_tariffs(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.tariffs import bill

    got = await bill.latest(request.app.state.engine)
    if not got:
        return {"text": "No energy bill has been compared yet: press Compare tariffs on a bill on the Inbox or Scans page.", "data": None}
    return {"text": " ".join(bill.said(o) for o in got[:3]), "data": got[:3]}


TOOLS: list[Tool] = [
    Tool(
        "bill_tariffs",
        "The cheapest gas and electricity tariffs for the house an energy bill is for (any house, not only this one), "
        "from the bills compared on the Inbox or Scans page, against what it pays now.",
        {"type": "object", "properties": _props()},
        bill_tariffs,
        title="Tariffs for a bill",
        summary="The cheapest tariffs for the house on the latest energy bill compared.",
        phrases=("what would that bill cost elsewhere", "is there a cheaper tariff for the other house"),
        kind="query",
    ),
    Tool(
        "tariff_verdict",
        "Whether the recommended electricity tariff really saves money once the car, hot water and battery are "
        "re-planned to suit each tariff, and where the saving comes from.",
        {"type": "object", "properties": _props()},
        tariff_verdict,
        title="Tariff verdict",
        summary="Does moving to the recommended tariff hold up when use is re-planned for it?",
        phrases=("is the tariff recommendation right", "would one cheap window beat three"),
        kind="query",
    ),
    Tool(
        "best_tariff",
        "Which electricity tariff (import and export) would cost least for this house's real use, at today's "
        "rates, and the saving against the current one.",
        {"type": "object", "properties": _props()},
        best_tariff,
        title="Best tariff",
        summary="Which electricity tariff would cost least for this house's real use, and the saving.",
        phrases=("what's the best tariff for us", "could I save on another tariff"),
        kind="query",
    ),
]
