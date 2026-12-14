"""Which kind of email it is, from who first sent it: school, activities (scouts, guides, clubs), shopping, or unsorted.

The services schools and clubs send through are known here; anything else is "unsorted" until someone labels a sender
on the Inbox page, which makes a rule (kept in the database: the household's own senders never go in the code). A rule
matches a whole address ("office@school.example") or a domain and everything under it ("school.example").
"""

from __future__ import annotations

CATEGORIES = {"school": "School", "activities": "Clubs and activities", "shopping": "Shopping and deliveries", "other": "Other",
              "unsorted": "Unsorted"}  # fmt: skip

# The services that send for schools, clubs and shops in the UK (their own domains).
KNOWN: dict[str, str] = {
    # schools: management systems, messaging, payments, homework and journals
    "sch.uk": "school", "arbor-education.com": "school", "arbor.sc": "school", "parentpay.com": "school", "parentmail.co.uk": "school",
    "weduc.co.uk": "school", "weduc.com": "school", "bromcom.com": "school", "schoolcomms.com": "school", "schoolgateway.com": "school",
    "scopay.com": "school", "schoolmoney.co.uk": "school", "groupcall.com": "school", "classdojo.com": "school", "edulinkone.com": "school",
    "satchelone.com": "school", "teamsatchel.com": "school", "tapestryjournal.com": "school", "seesaw.me": "school",
    "studybugs.com": "school", "scholarpack.com": "school", "schoolping.co.uk": "school", "parentapp.co.uk": "school",
    "schoolspider.co.uk": "school", "eschools.co.uk": "school", "juniperwebsites.co.uk": "school", "isams.co.uk": "school",
    "wonde.com": "school", "sparxmaths.uk": "school", "mathletics.com": "school", "educationcity.com": "school",
    # clubs and activities
    "onlinescoutmanager.co.uk": "activities", "scouts.org.uk": "activities", "girlguiding.org.uk": "activities",
    "spond.com": "activities", "teamsnap.com": "activities", "heja.io": "activities", "classforkids.io": "activities",
    "clubbuzz.co.uk": "activities", "pitchero.com": "activities", "thefa.com": "activities", "swimming.org": "activities",
    # shops and deliveries
    "tesco.com": "shopping", "sainsburys.co.uk": "shopping", "ocado.com": "shopping", "asda.com": "shopping", "morrisons.com": "shopping",
    "waitrose.com": "shopping", "aldi.co.uk": "shopping", "lidl.co.uk": "shopping", "iceland.co.uk": "shopping", "co-operative.coop": "shopping",
    "amazon.co.uk": "shopping", "amazon.com": "shopping", "johnlewis.co.uk": "shopping", "argos.co.uk": "shopping", "ebay.co.uk": "shopping",
    "ebay.com": "shopping", "boots.com": "shopping", "next.co.uk": "shopping", "marksandspencer.com": "shopping", "currys.co.uk": "shopping",
    "screwfix.com": "shopping", "toolstation.com": "shopping", "ikea.com": "shopping", "royalmail.com": "shopping", "dpd.co.uk": "shopping",
    "evri.com": "shopping", "yodel.co.uk": "shopping", "parcelforce.com": "shopping", "dhl.co.uk": "shopping",
}  # fmt: skip


def _domains(address: str) -> list[str]:
    """The domain and each domain it is part of: a@mail.school.sch.uk -> mail.school.sch.uk, school.sch.uk, sch.uk."""
    d = address.rsplit("@", 1)[-1].lower().strip(".")
    parts = d.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


def category(address: str, rules: dict[str, str]) -> tuple[str, str]:
    """(category, why) for an original sender. The household's rules come first (a whole address, then the most specific
    domain), then the known services."""
    a = (address or "").lower()
    if not a:
        return "unsorted", "no sender could be read"
    if a in rules:
        return rules[a], "your rule for " + a
    for d in _domains(a):
        if d in rules:
            return rules[d], "your rule for " + d
    for d in _domains(a):
        if d in KNOWN:
            return KNOWN[d], d + " is a known " + CATEGORIES[KNOWN[d]].lower() + " sender"
    return "unsorted", "an unknown sender"


def rule_key(address: str, whole_domain: bool) -> str:
    a = address.lower()
    return a.rsplit("@", 1)[-1] if whole_domain else a
