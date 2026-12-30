"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props


async def charging_plan(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.planner.api import charging

    c = await charging(request, days=7)
    last = c["latest"]
    if not last:
        return {"text": "The planner has not made a decision yet.", "data": c}
    do = {
        "charge": "charge the car",
        "wait": "wait",
        "full": "stop",
        "off": "do nothing",
        "unplugged": "do nothing",
    }.get(str(last["plan"]), str(last["plan"]))
    text = f"World Assistant would {do}: {last['why']}. Home Assistant's plan is {last['ha_plan'] or 'not known'}."
    if c["agreed_pct"] is not None:
        text += f" They agreed {c['agreed_pct']}% of the time this week."
    return {"text": text, "data": c}


async def evening_demand(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.planner.api import demand_report

    d = await demand_report(request.app.state.engine, request.app.state.redis)
    if d.get("error"):
        return {"text": d["error"], "data": d}
    f, t = d["fit"], d.get("tomorrow")
    if not f.get("enough"):
        c = d.get("counts")
        if c:  # say which side is short: the join of the two is what the fit needs
            f["why"] += (
                f" Home Assistant gave {c['ha_hours']} hourly readings of {d['statistic']}, "
                f"{c['ha_evenings']} of them whole evenings; the weather covers {c['weather_days']} past days."
            )
            if (
                c["ha_hours"] < 24 * 10
            ):  # far fewer than ten days of hours: the statistic itself is the short side
                f["why"] += (
                    " The weather is not the short side: Home Assistant has hardly any history for that statistic. "
                    "Pick another house-use statistic in the planner's settings (Modules), or check this one is recorded."
                )
        return {"text": f["why"], "data": d}
    text = f"Evening use is {f['verdict']} from the cold (R² {f['r2']} over {f['days']} evenings)."
    if t:
        text += f" Tomorrow evening likely {t['likely_kwh']} kWh, 9 in 10 under {t['nine_in_ten_kwh']} kWh."
    return {"text": text, "data": d}


TOOLS: list[Tool] = [
    Tool(
        "charging_plan",
        "What World Assistant would do with the car's charging now and why, beside Home Assistant's plan.",
        {"type": "object", "properties": _props()},
        charging_plan,
        title="Charging plan",
        summary="What World Assistant would do with the car's charging now, and why.",
        phrases=("what's the charging plan", "will the car charge tonight"),
        kind="query",
    ),
    Tool(
        "evening_demand",
        "How predictable the house's evening electricity use is from the weather, and tomorrow evening's likely use.",
        {"type": "object", "properties": _props()},
        evening_demand,
        title="Evening demand",
        summary="How predictable the house's evening electricity use is from the weather, and tomorrow's likely use.",
        phrases=("how much will we use this evening", "is tonight's demand predictable"),
        kind="query",
    ),
]
