"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props, _wrap


def week_words(w: dict[str, Any]) -> str:
    """The week's restarts, drops, weak signal and faults, and what the faults mostly were. Pure."""
    n = lambda k, one: f"{w[k]} {one}{'' if w[k] == 1 else 's'}"
    out = [n("boots", "restart"), n("drops", "drop")]
    if w.get("weak_signal"):
        out.append(f"weak signal {w['weak_signal']} time{'' if w['weak_signal'] == 1 else 's'}")
    m = w.get("main_fault")
    out.append(n("faults", "fault") + (f" ({'mostly ' if w['faults'] > m['times'] else ''}{m['words']}, {m['code']})" if m else ""))
    return ", ".join(out)


async def charger(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.ocpp.api import overview

    d = await _wrap(overview(request))
    if not d["chargers"]:
        return {"text": "No charger has connected to World Assistant yet.", "data": d}
    parts = []
    for c in d["chargers"]:
        s = c.get("session")
        st = c.get("state") or {}
        line = f"The charger {c['id']}: {st.get('word') or c.get('status') or 'unknown'}" + (
            f" ({st['why']})" if st.get("why") else ""
        )
        if c.get("error_code") and c["error_code"] != "NoError" and st.get("word") != "Fault":
            line += f", reporting {c['error_code']}"
        w = c["week"]
        line += f". This week: {week_words(w)}."
        if s and not s.get("stopped_at"):
            line += " A session is in progress."
        parts.append(line)
    return {"text": " ".join(parts), "data": d}


async def charge_now(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.ocpp import chargenow

    engine, redis = request.app.state.engine, request.app.state.redis
    if args.get("stop"):
        d = await chargenow.end(engine, redis, "asked the assistant")
        text = ("Charge now ended: back to " + str(d.get("mode") or "auto").capitalize() + ".") if "mode" in d else "Charge now was not on."
        return {"text": text, "data": d}
    d = await chargenow.start(engine, redis, "asked the assistant")
    if not d["chargers"]:
        return {"text": "No charger has connected to World Assistant, so there is nothing to start.", "data": d}
    failed = [f"{cid}: {v.get('error')}" for cid, x in d["chargers"].items() for v in x.values() if isinstance(v, dict) and v.get("ok") is False]
    text = "Charging now, whatever the plan or the target say. " + d["note"] + (" But: " + "; ".join(failed) if failed else "")
    return {"text": text, "data": d}


TOOLS: list[Tool] = [
    Tool(
        "charger",
        "The car charger: whether it is connected and charging, its power, and how often it has restarted, "
        "dropped off, had a weak signal or reported a fault this week, and what the faults mostly were (World Assistant's own OCPP server).",
        {"type": "object", "properties": _props()},
        charger,
        title="Car charger",
        summary="Whether the car charger is connected and charging, its power, and recent restarts, drops and faults.",
        phrases=("is the car charging", "what's the charger doing"),
        kind="query",
    ),
    Tool(
        "charge_now",
        "Start charging the car now, whatever else is set: the charger goes to On (the charging plan, Home Assistant, the "
        "planner and the car's target are ignored), any current limit is lifted and a charge is started, until the car is "
        "unplugged; then back to the mode from before. stop=true ends it early. The car's own charge limit still applies.",
        {"type": "object", "properties": _props(stop=("boolean", "true to end Charge now and go back to the mode from before"))},
        charge_now,
        title="Charge the car now",
        summary="Start charging the car straight away, ignoring the plan, until it is unplugged.",
        phrases=("charge the car now", "start charging the car", "stop charge now"),
        kind="action",
    ),
]
