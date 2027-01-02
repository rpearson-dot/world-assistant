"""Build a tracker config from a few plain choices, so nobody has to write stop ids or JSON.

Given a line's stop order in both directions, the stop you board at and the stop you need to
reach, this works out the direction, the opposite-side stop at the target (for buses that
terminate there), the stop before the target, and the legs to time.
"""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any

Seqs = dict[str, list[dict[str, str]]]  # direction -> [{id, name}]


class SetupError(ValueError):
    pass


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def slug(name: str, limit: int = 18) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:limit].strip("_")
    return s if s and s[0].isalpha() else f"s_{s}"[:limit] or "stop"


def describe(seqs: Seqs) -> dict[str, Any]:
    """Stops by direction, labelled by where that direction ends up."""
    return {
        d: {
            "towards": stops[-1]["name"] if stops else "",
            "stops": [{**s, "pos": i} for i, s in enumerate(stops)],
        }
        for d, stops in seqs.items()
    }


def _find(seqs: Seqs, sid: str) -> tuple[str, int]:
    for d, stops in seqs.items():
        for i, s in enumerate(stops):
            if s["id"] == sid:
                return d, i
    raise SetupError(f"stop {sid} is not on this line")


def _pair(seqs: Seqs, board_sid: str, target_sid: str) -> tuple[str, int, int]:
    """The direction that goes from one stop to the other, and where each is in it. A stop can serve both directions (a
    bus station, a hospital turning loop) or come twice in one, so every place it appears is tried; the shortest ride wins."""
    b_dir, _ = _find(seqs, board_sid)
    _find(seqs, target_sid)
    at = {d: ([i for i, s in enumerate(ss) if s["id"] == board_sid], [i for i, s in enumerate(ss) if s["id"] == target_sid]) for d, ss in seqs.items()}
    rides = [(t - b, d, b, t) for d, (bs, ts) in at.items() for b in bs for t in ts if t > b]
    if rides:
        _, d, b, t = min(rides, key=lambda r: r[0])
        return d, b, t
    if any(bs and ts for bs, ts in at.values()):
        raise SetupError("the stop you need to reach comes before the stop you get on at in that direction")
    raise SetupError("the two stops are on opposite sides of the road: no bus goes from "
                     f"{seqs[b_dir][at[b_dir][0][0]]['name']} to the stop chosen. Pick the stop across the road for one of them")  # fmt: skip


def _opposite_same_name(seqs: Seqs, direction: str, name: str) -> dict[str, str] | None:
    for d, stops in seqs.items():
        if d != direction:
            for s in stops:
                if norm(s["name"]) == norm(name):
                    return s
    return None


def build_config(
    line: str,
    seqs: Seqs,
    board_sid: str,
    target_sid: str,
    watch_sids: list[str] | None = None,
    earliest: str = "07:00",
    deadline: str = "08:10",
    min_travel_min: int = 12,
    poll_start: str = "06:30",
    poll_end: str = "09:30",
) -> dict[str, Any]:
    b_dir, b_pos, t_pos = _pair(seqs, board_sid, target_sid)
    route = seqs[b_dir]
    board, target = route[b_pos], route[t_pos]
    used: set[str] = set()
    stops: list[dict[str, str]] = []

    def add(key: str, s: dict[str, str], label: str, place: str | None = None) -> str:
        base, n = key, 2
        while key in used:
            key, n = f"{base}_{n}", n + 1
        used.add(key)
        item = {"key": key, "sid": s["id"], "label": label}
        if place:
            item["place"] = place
        stops.append(item)
        return key

    k_board = add("board", board, board["name"])
    watched: list[tuple[int, str]] = []
    for sid in watch_sids or []:
        on_way = next((i for i in range(b_pos + 1, t_pos) if route[i]["id"] == sid), None)
        d, pos = (b_dir, on_way) if on_way is not None else _find(seqs, sid)
        s = seqs[d][pos]
        if sid in (board_sid, target_sid) or any(x["sid"] == sid for x in stops):
            continue
        place = slug(s["name"])
        other = _opposite_same_name(seqs, d, s["name"])
        if other and other["id"] == sid:  # one stop for both directions: there is no other side to watch
            other = None
        side = "towards " + (seqs[d][-1]["name"] if seqs[d] else d)
        key = add(
            slug(s["name"]) + "_" + d[:3], s, f"{s['name']} ({side})", place if other else None
        )
        if other and not any(x["sid"] == other["id"] for x in stops):
            od = next(dd for dd, ss in seqs.items() if dd != d and other in ss)
            add(
                slug(s["name"]) + "_" + od[:3],
                other,
                f"{other['name']} (towards {seqs[od][-1]['name']})",
                place,
            )
        if d == b_dir and b_pos < pos < t_pos:
            watched.append((pos, key))
    k_before = None
    if t_pos - 1 > b_pos:  # a stop already watched is not followed twice
        before = route[t_pos - 1]
        k_before = next((x["key"] for x in stops if x["sid"] == before["id"]), None) or add("before_target", before, before["name"])
    k_target = add("target", target, target["name"])
    ret = _opposite_same_name(seqs, b_dir, target["name"])
    if ret and any(x["sid"] == ret["id"] for x in stops):  # the same stop serves both directions
        ret = None
    k_ret = add("target_return", ret, f"{ret['name']} (return side)") if ret else None
    chain = [k_board, *[k for _, k in sorted(watched)], k_target]
    cfg: dict[str, Any] = {
        "line": line,
        "stops": stops,
        "target": {
            "board": k_board,
            "alight": k_target,
            "alight_return": k_ret,
            "before_alight": k_before,
            "direction": b_dir,
        },
        "segments": [[a, b] for a, b in pairwise(chain)],
        "earliest": earliest,
        "deadline": deadline,
        "min_travel_min": min_travel_min,
        "poll_start": poll_start,
        "poll_end": poll_end,
    }
    return cfg


def _shift(hhmm: str, minutes: int) -> str:
    m = min(max(int(hhmm[:2]) * 60 + int(hhmm[3:]) + minutes, 0), 23 * 60 + 59)
    return f"{m // 60:02d}:{m % 60:02d}"


def return_stops(seqs: Seqs, board_sid: str, target_sid: str) -> dict[str, Any]:
    """The way back's stops as found by name (the other side of the road usually has the same name), or None for the
    one not found; and every stop of the other direction, to choose from when a name differs."""
    b_dir, b_pos, t_pos = _pair(seqs, board_sid, target_sid)
    t_dir = b_dir
    start = _opposite_same_name(seqs, t_dir, seqs[t_dir][t_pos]["name"])
    end = _opposite_same_name(seqs, b_dir, seqs[b_dir][b_pos]["name"])
    other = next((d for d in seqs if d != b_dir), None)
    return {"board": start["id"] if start else None, "target": end["id"] if end else None,
            "board_for": seqs[t_dir][t_pos]["name"], "target_for": seqs[b_dir][b_pos]["name"],
            "choices": [{"id": x["id"], "name": x["name"]} for x in seqs.get(other, [])] if other else []}  # fmt: skip


def return_config(
    line: str, seqs: Seqs, board_sid: str, target_sid: str, earliest: str, deadline: str,
    back_board: str | None = None, back_target: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The way back: from the other side of the stop you went to, to the other side of the stop you set off from (or
    the stops chosen, where the other side has another name). Its own window (for example 15:00 to 17:30), polled from
    half an hour before to an hour after it."""
    found = return_stops(seqs, board_sid, target_sid)
    start_id, end_id = back_board or found["board"], back_target or found["target"]
    for sid, original in ((start_id, found["board_for"]), (end_id, found["target_for"])):
        if sid is None:
            raise SetupError(
                f"there is no stop called {original} on the way back: choose the stop on the other side of the road"
            )
    start, end = {"id": start_id}, {"id": end_id}
    return build_config(
        line, seqs, start["id"], end["id"], None, earliest, deadline,  # type: ignore[index]
        poll_start=_shift(earliest, -30), poll_end=_shift(deadline, 60),
    )  # fmt: skip
