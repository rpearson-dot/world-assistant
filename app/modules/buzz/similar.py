"""Do many posts say the same thing? Pure functions: near-duplicate clusters, shared catchphrases, and what they add up to.

This measures behaviour only: the same words from several accounts, close together in time. It does not read what is being
said or judge it, and it applies the same way to every party and cause. A cluster can be people repeating a line they like or
a campaign sharing its talking point as easily as a network of bots, so the labels say what was seen, never who is behind it.
Post text is read in memory and dropped; nothing here is stored.
"""

from __future__ import annotations

import re
import zlib
from datetime import datetime
from typing import Any

SHINGLE = 3
SAME = 0.45  # the mean of the overlap of their content words and of their word triples, at which two posts are the same message
MIN_WORDS = 5
MIN_CLUSTER = 3
COORD_POSTS, COORD_ACCOUNTS, COORD_SPAN_S = 5, 4, 30 * 60
YOUNG_DAYS = 30
STOP = frozenset(["a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has", "have", "he", "her", "his", "i", "in", "is", "it", "its", "me", "my", "not", "of", "on", "or", "our", "she", "so", "that", "the", "their", "them", "there", "they", "this", "to", "was", "we", "were", "what", "when", "who", "will", "with", "you", "your"])  # fmt: skip

_URL = re.compile(r"https?://\S+|www\.\S+")
_MENTION = re.compile(r"@[\w.-]+")
_TAG = re.compile(r"#\w+")
_WORD = re.compile(r"[a-z0-9']+")


def clean(text: str) -> list[str]:
    t = _TAG.sub(" ", _MENTION.sub(" ", _URL.sub(" ", text.lower())))
    return _WORD.findall(t)


def shingles(words: list[str], k: int = SHINGLE) -> frozenset[int]:
    if len(words) < k:
        return frozenset()
    return frozenset(zlib.crc32(" ".join(words[i : i + k]).encode()) for i in range(len(words) - k + 1))


def jaccard(a: frozenset[int], b: frozenset[int]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _content(words: list[str]) -> frozenset[int]:
    return frozenset(zlib.crc32(w.encode()) for w in words if w not in STOP)


def similarity(a: tuple[frozenset[int], frozenset[int]], b: tuple[frozenset[int], frozenset[int]]) -> float:
    """Half the overlap of the two posts' content words (so a swapped word still matches) and half that of their word triples (so two
    people describing the same event in their own words do not)."""
    return (jaccard(a[0], b[0]) + jaccard(a[1], b[1])) / 2


def clusters(posts: list[dict[str, Any]], same: float = SAME) -> list[dict[str, Any]]:
    """Groups of three or more posts saying nearly the same thing. Each post has text, by (an account id) and at (a time).
    Returns [{posts, accounts, span_s, shared_link}] biggest first; the posts are indexes into the list given."""
    reps: list[tuple[tuple[frozenset[int], frozenset[int]], list[int]]] = []
    for i, p in enumerate(posts):
        words = clean(p["text"])
        if len(words) < MIN_WORDS:
            continue
        sig = (_content(words), shingles(words))
        for rep, members in reps:
            if similarity(rep, sig) >= same:
                members.append(i)
                break
        else:
            reps.append((sig, [i]))
    out = []
    for _, members in reps:
        if len(members) < MIN_CLUSTER:
            continue
        times = [posts[i]["at"] for i in members]
        urls = [frozenset(_URL.findall(posts[i]["text"])) for i in members]
        shared = all(urls) and len(set(urls)) == 1
        out.append({"posts": members, "accounts": {posts[i]["by"] for i in members}, "n": len(members),
                    "span_s": int((max(times) - min(times)).total_seconds()), "shared_link": shared})  # fmt: skip
    return sorted(out, key=lambda c: -c["n"])


def phrases(posts: list[dict[str, Any]], skip: str = "", min_accounts: int = 6, share: float = 0.08) -> list[dict[str, Any]]:
    """Wordings (three or four words) used by many different accounts in the batch: a catchphrase spreading. Wordings that are only
    ordinary words, or that contain the area's own name (every post has it), are left out. [{phrase, accounts}] most-used first, at most three."""
    skip_w = set(clean(skip))
    seen: dict[tuple[str, ...], set[str]] = {}
    for p in posts:
        w = clean(p["text"])
        for n in (3, 4):
            for i in range(len(w) - n + 1):
                g = tuple(w[i : i + n])
                if any(x in skip_w for x in g) or all(x in STOP for x in g) or sum(x in STOP for x in g) > n - 2:
                    continue
                seen.setdefault(g, set()).add(p["by"])
    need = max(min_accounts, int(share * len(posts)))
    ranked = sorted(((g, a) for g, a in seen.items() if len(a) >= need), key=lambda x: (-len(x[1]), -len(x[0])))
    out: list[dict[str, Any]] = []
    for g, a in ranked:  # a shorter wording inside one already chosen is the same phrase
        s = " ".join(g)
        if any(s in o["phrase"] for o in out):
            continue
        out.append({"phrase": s, "accounts": len(a)})
        if len(out) == 3:
            break
    return out


def account_signs(profiles: list[dict[str, Any]], now: datetime) -> dict[str, int]:
    """From account details already fetched (not kept): how many are new, and how many have nothing filled in at all."""
    young = empty = 0
    for p in profiles:
        made = p.get("created")
        if isinstance(made, datetime) and (now - made).days < YOUNG_DAYS:
            young += 1
        if not p.get("avatar") and not p.get("bio") and (p.get("followers") or 0) < 5:
            empty += 1
    return {"checked": len(profiles), "young": young, "empty": empty}


def label(cluster: dict[str, Any] | None, signs: dict[str, int] | None = None) -> dict[str, Any]:
    """What a cluster is called: 'repeated' (the same words, several accounts), 'coordinated' (and close in time, or sharing one
    link), 'automation' (and most of the accounts new or empty). Says how many posts and accounts, so it can be checked."""
    if not cluster or len(cluster["accounts"]) < 2:
        return {"level": None}
    accounts = len(cluster["accounts"])
    level = "repeated"
    if cluster["n"] >= COORD_POSTS and accounts >= COORD_ACCOUNTS and (cluster["span_s"] <= COORD_SPAN_S or cluster["shared_link"]):
        level = "coordinated"
        if signs and signs["checked"] >= 4 and (signs["young"] + signs["empty"]) * 2 >= signs["checked"]:
            level = "automation"
    return {"level": level, "posts": cluster["n"], "accounts": accounts, "span_min": round(cluster["span_s"] / 60),
            "young": (signs or {}).get("young"), "empty": (signs or {}).get("empty"), "checked": (signs or {}).get("checked")}  # fmt: skip


WORDS = {
    "repeated": "repeated wording",
    "coordinated": "coordinated posting",
    "automation": "possible automation",
}


def describe(lab: dict[str, Any]) -> str:
    if not lab.get("level"):
        return ""
    s = f"{WORDS[lab['level']]}: {lab['posts']} near-identical posts from {lab['accounts']} accounts"
    if lab["span_min"] is not None:
        s += f" within {lab['span_min']} minutes" if lab["span_min"] else " within a minute"
    if lab.get("checked"):
        s += f"; of {lab['checked']} accounts checked, {lab['young']} under a month old and {lab['empty']} with nothing filled in"
    return s
