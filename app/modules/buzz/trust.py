"""How far to trust an unusual-chatter flag, from what is known about it. Pure: it turns facts into app.confidence reasons."""

from __future__ import annotations

from typing import Any

from app.confidence import rate

# Area names that are also surnames, other places or ordinary words: a post naming them may not be about the area.
AMBIGUOUS = frozenset(["newport", "richmond", "bury", "wells", "bath", "reading", "mansfield", "sutton", "ashford", "bolton", "lancaster", "st", "albans", "durham", "derby", "oxford", "cambridge", "windsor", "kingston", "wakefield", "chester", "hamilton", "newcastle", "preston", "stirling", "perth", "victoria", "harrow", "enfield", "barking", "ealing"])  # fmt: skip


def ambiguous(name: str) -> bool:
    return len(name.split()) == 1 and name.lower() in AMBIGUOUS


def flag_confidence(*, accounts: int, history_hours: float, learning: bool, name: str, repeated_share: float, label: str | None,
                    news: dict[str, int] | None, official: int = 0, fresh: bool = True) -> dict[str, Any]:  # fmt: skip
    """accounts: different accounts behind the incident posts in the last hour. news: {n, incident} counted in the last few hours,
    or None if it could not be asked. official: how many official sources (TfL, roads, flood, power...) report something there."""
    r: list[tuple[int, str]] = []
    r.append((2, f"{accounts} different accounts") if accounts >= 8 else (1, f"{accounts} different accounts") if accounts >= 4 else (-1, f"only {accounts} different accounts"))
    if news is None:
        r.append((0, "news coverage not checked"))
    elif news["incident"] >= 3:
        r.append((2, f"{news['incident']} news pieces about an incident there in the last hours"))
    elif news["incident"] >= 1:
        r.append((1, f"{news['incident']} news piece about an incident there"))
    else:
        r.append((0, "no news coverage of an incident yet (it can lag)"))
    if official:
        r.append((2, f"{official} official source{'s' if official > 1 else ''} (transport, roads, flood or power) report something there"))
    r.append((1, "a week or more of history for this area") if history_hours >= 168 else (-1, "still learning what is usual here") if learning else (0, "some history for this area"))
    if ambiguous(name):
        r.append((-1, f"'{name}' is also another place or a surname, so some posts may be about something else"))
    if label == "automation":
        r.append((-2, "much of it looks automated"))
    elif label == "coordinated":
        r.append((-1, "much of it is coordinated posting of the same words"))
    elif repeated_share >= 0.5:
        r.append((-1, f"{round(repeated_share * 100)}% of the posts repeat the same wording"))
    if not fresh:
        r.append((-1, "the last read was a while ago"))
    unconfirmed = not official and (news is None or news["incident"] == 0)
    return rate(r, cap="medium" if unconfirmed else None)  # social talk alone is never "high"
