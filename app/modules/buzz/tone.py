"""Reading a post: is it about an incident, and is it glad or unhappy?

Both are crude on purpose. A word list is easy to check and to correct, runs on the NAS, and sends nothing anywhere. It
will be wrong about sarcasm, dialect and jokes, which is why the answers are always shown as rough, with a count, and
only when there are enough posts for the share to mean something.
"""

from __future__ import annotations

import re

# Words that make a post read as something happening now. Phrases are matched as a whole; a bare word must stand alone.
INCIDENT = {
    "police": "police", "ambulance": "ambulance", "paramedics": "ambulance", "fire engine": "fire", "fire engines": "fire",
    "fire brigade": "fire", "fire service": "fire", "on fire": "fire", "fire": "fire", "smoke": "smoke", "explosion": "explosion",
    "explosions": "explosion", "evacuated": "evacuation", "evacuation": "evacuation", "evacuating": "evacuation",
    "road closed": "road closed", "roads closed": "road closed", "road closure": "road closed", "cordon": "cordon",
    "cordoned": "cordon", "helicopter": "helicopter", "sirens": "sirens", "siren": "sirens", "blue lights": "sirens",
    "stabbing": "stabbing", "stabbed": "stabbing", "shooting": "shooting", "gunshots": "shooting", "collision": "crash",
    "crash": "crash", "crashed": "crash", "gas leak": "gas leak", "flooding": "flooding", "flooded": "flooding",
    "power cut": "power cut", "power outage": "power cut", "major incident": "major incident", "bomb": "bomb",
    "suspicious package": "bomb", "lockdown": "lockdown", "trapped": "rescue", "rescue": "rescue", "arrested": "police",
}  # fmt: skip

# Not about an incident, whatever the word: "this is fire", a crash course, a fire emoji.
NOT_INCIDENT = re.compile(r"🔥|\bthis is fire\b|\bcrash course\b|\bfire sale\b|\bcrash (?:out|diet|test)\b|\bfire up\b|\bsmoke (?:break|free|alarm test)\b", re.IGNORECASE)

POSITIVE = frozenset(["love", "loved", "loving", "lovely", "great", "brilliant", "fab", "fabulous", "excellent", "delicious", "beautiful", "nice", "happy", "good", "best", "amazing", "enjoy", "enjoyed", "enjoying", "fantastic", "cheers", "wonderful", "superb", "gorgeous", "perfect", "fun", "friendly", "cosy", "tasty", "lush", "cracking", "delighted", "pleased", "thanks", "thank", "recommend", "recommended"])  # fmt: skip
NEGATIVE = frozenset(["terrible", "awful", "rubbish", "shocking", "disgusting", "dirty", "rude", "worst", "bad", "horrible", "dangerous", "angry", "sad", "scary", "nightmare", "mess", "broken", "avoid", "disappointing", "disappointed", "appalling", "dreadful", "grim", "filthy", "unsafe", "furious", "annoyed", "annoying", "useless", "pathetic", "overpriced", "cold", "slow"])  # fmt: skip
NEGATORS = frozenset({"not", "no", "never", "isnt", "isn't", "wasnt", "wasn't", "dont", "don't", "didnt", "didn't", "hardly", "without"})
_WORD = re.compile(r"[a-z']+")
_TERMS = sorted(INCIDENT, key=len, reverse=True)
_TERM_RE = re.compile(r"\b(" + "|".join(re.escape(t) for t in _TERMS) + r")\b", re.IGNORECASE)


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def incident_terms(text: str) -> list[str]:
    """The kinds of incident a post is about (police, fire, road closed...), each once, in the order found."""
    if not text or NOT_INCIDENT.search(text):
        return []
    seen: list[str] = []
    for m in _TERM_RE.finditer(text):
        kind = INCIDENT[m.group(1).lower()]
        if kind not in seen:
            seen.append(kind)
    return seen


def mentions(text: str, name: str) -> bool:
    """The area's name as a whole word, any case: a search hit that only contains it inside another word does not count."""
    n = name.strip()
    return bool(n) and re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", text, re.IGNORECASE) is not None


def score(text: str) -> int:
    """Glad words minus unhappy words, with a negator in the two words before turning a word round. 0 is neutral."""
    ws = words(text)
    total = 0
    for i, w in enumerate(ws):
        s = 1 if w in POSITIVE else -1 if w in NEGATIVE else 0
        if s and any(p in NEGATORS for p in ws[max(0, i - 2) : i]):
            s = -s
        total += s
    return total


def tone(text: str) -> str:
    """'positive', 'negative' or 'neutral'. A post about an incident is not counted as unhappy for being about one."""
    s = score(text)
    return "positive" if s >= 1 else "negative" if s <= -1 else "neutral"
