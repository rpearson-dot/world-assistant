"""Where the house's energy came from and where it went. Pure: hourly kWh in, source-to-target links out.

Sources: solar, the battery (discharging), the grid (import). Targets: the house, the car, the heat pump, the battery
(charging) and the grid (export). The house is what is left of the total use after the car and the heat pump.

Each hour is shared out by the usual rule: solar serves the use first, then charges the battery, then is exported; the
battery serves what solar did not; the grid serves the rest of the use and any battery charging that solar did not. The
car and the heat pump take their share of every source in proportion to their part of the use. An hour is the finest
the statistics keep, so energy that moved both ways inside one hour is netted.
"""

from __future__ import annotations

from typing import Any

KEYS = (
    "solar",
    "grid_import",
    "grid_export",
    "battery_charge",
    "battery_discharge",
    "load",
    "car",
    "heat_pump",
)
SOURCES = ("solar", "battery", "grid")
TARGETS = ("house", "car", "heat_pump", "battery", "export")
LABELS = {
    "solar": "Solar",
    "battery": "Battery",
    "grid": "Grid",
    "house": "House",
    "car": "Car",
    "heat_pump": "Heat pump",
    "export": "Export",
}


def _take(avail: float, need: float) -> float:
    return max(0.0, min(avail, need))


def hour_links(h: dict[str, float]) -> dict[tuple[str, str], float]:
    """One hour's links, source to target, in kWh. Missing keys count as zero."""
    g = lambda k: max(0.0, float(h.get(k) or 0.0))
    solar, gin, gout, bchg, bdis = (
        g("solar"),
        g("grid_import"),
        g("grid_export"),
        g("battery_charge"),
        g("battery_discharge"),
    )
    if h.get("load") is not None:
        use = g("load")
    else:  # not measured: what the other flows leave over
        use = max(0.0, solar + gin + bdis - gout - bchg)
    s_use = _take(solar, use)
    s_batt = _take(solar - s_use, bchg)
    s_exp = _take(solar - s_use - s_batt, gout)
    b_use = _take(bdis, use - s_use)
    b_exp = _take(bdis - b_use, gout - s_exp)
    g_use = _take(gin, use - s_use - b_use)
    g_batt = _take(gin - g_use, bchg - s_batt)
    car, hp = min(g("car"), use), min(g("heat_pump"), use)
    if car + hp > use:
        car, hp = use * car / (car + hp), use * hp / (car + hp)
    shares = {"car": car / use if use else 0.0, "heat_pump": hp / use if use else 0.0}
    shares["house"] = max(0.0, 1.0 - shares["car"] - shares["heat_pump"])
    out: dict[tuple[str, str], float] = {}
    for src, amount in (("solar", s_use), ("battery", b_use), ("grid", g_use)):
        for tgt in ("house", "car", "heat_pump"):
            out[(src, tgt)] = amount * shares[tgt]
    out[("solar", "battery")], out[("grid", "battery")] = s_batt, g_batt
    out[("solar", "export")], out[("battery", "export")] = s_exp, b_exp
    return out


def totals(hours: dict[Any, dict[str, float]]) -> dict[tuple[str, str], float]:
    """Every hour's links added up."""
    acc: dict[tuple[str, str], float] = {}
    for h in hours.values():
        for k, v in hour_links(h).items():
            acc[k] = acc.get(k, 0.0) + v
    return acc


def summary(links: dict[tuple[str, str], float]) -> dict[str, Any]:
    """Nodes with their totals, and links, for drawing and for saying. Zero links are dropped."""
    nodes: dict[str, float] = {}
    out_links = []
    for (s, t), v in sorted(links.items()):
        if v < 0.005:
            continue
        out_links.append({"source": s, "target": t, "kwh": round(v, 2)})
        nodes[s] = nodes.get(s, 0.0) + v
    node_in: dict[str, float] = {}
    for link in out_links:
        node_in[link["target"]] = node_in.get(link["target"], 0.0) + link["kwh"]
    return {"links": out_links, "sources": {k: round(nodes.get(k, 0.0), 2) for k in SOURCES},
            "targets": {k: round(node_in.get(k, 0.0), 2) for k in TARGETS}}  # fmt: skip


def say(s: dict[str, Any], days: int) -> str:
    """The flow in a sentence or two."""
    src, tgt = s["sources"], s["targets"]
    total_in = sum(src.values())
    if total_in < 0.05:
        return "No energy flow recorded yet."
    parts = [f"{LABELS[k].lower()} {v:.1f} kWh" for k, v in src.items() if v >= 0.05]
    used = [f"{LABELS[k].lower()} {v:.1f}" for k, v in tgt.items() if v >= 0.05]
    text = f"Over the last {days} day{'s' if days != 1 else ''}, energy came from {', '.join(parts)} and went to {', '.join(used)} (kWh)."
    sol = src.get("solar", 0.0)
    if sol >= 0.5:
        exp = next(
            (
                link["kwh"]
                for link in s["links"]
                if (link["source"], link["target"]) == ("solar", "export")
            ),
            0.0,
        )
        text += f" Of the solar, {100 * (sol - exp) / sol:.0f}% was used at home or stored."
    return text
