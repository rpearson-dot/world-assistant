"""What kind of action a request is, for the shadow report: house-critical, core (secrets and system), or people.

Two meanings of "critical", kept apart (agreed 2 Dec):
  * core to World Assistant (SECRETS, "secrets and system"): could break or expose World Assistant itself: keys, backups
    and restore, updates, outside modules. A mistake locks you out, leaks a key or loses data, home or away.
  * critical to the household (HOUSE_CRITICAL): an immediate real-world effect on the people living there. The test: does
    it have a physical effect (heat, power, water, safety, the network) that someone would notice within hours, and is it
    hard to undo from a phone? Money alone does not count: a dearer night of electricity is not critical, a cold house
    or a battery empty before an outage is.
Everything else is an ordinary action (any full user) or a setting (an admin, no elevation), and is not in this list.

By that test only these are house-critical: radiator valve control, the inverter's charge and discharge windows, and the
switches that hand World Assistant control for the first time (the heat pump, the inverter, the planner, the rooms'
look-ahead). Those switches share an endpoint with ordinary settings, so changing them is flagged too; the path cannot
tell the two apart.

The list is carried here, in the core, because it is a safety list: changing it takes a release, not a toggle, so it cannot
be quietly widened. Reading is never in the list. Nothing is refused because of this yet: a request in one of these
classes made without elevated rights is only recorded as "would have needed elevated rights"."""

from __future__ import annotations

import re

HOUSE_CRITICAL = "house_critical"
SECRETS = "secrets"
PEOPLE = "people"
NEEDS_ELEVATION = (HOUSE_CRITICAL, SECRETS, PEOPLE)

_W = ("POST", "PUT", "PATCH", "DELETE")
_RULES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    # heat and power: the radiator valves, and when the battery charges and discharges
    (HOUSE_CRITICAL, _W, r"^/v1/rooms/control$"),
    (HOUSE_CRITICAL, _W, r"^/v1/sunsynk/slots$"),
    # handing World Assistant control (shadow to acting) of the inverter, the heat pump, the charger plan and the rooms
    (HOUSE_CRITICAL, _W, r"^/v1/sunsynk/settings$"),
    (HOUSE_CRITICAL, _W, r"^/v1/ecodan/control$"),
    (HOUSE_CRITICAL, _W, r"^/v1/planner/settings$"),
    (HOUSE_CRITICAL, _W, r"^/v1/rooms/preheat/acting$"),
    # core: keys, backups, updates and outside modules
    (SECRETS, _W, r"^/v1/settings/keys(/.*)?$"),
    (SECRETS, _W, r"^/v1/backups(/.*)?$"),
    # updates: the switch and the request to update now are guarded; the updater's own reports (claim, available,
    # progress, report) are not, since it posts them with no person signed in and a refusal would stall an update
    (SECRETS, _W, r"^/v1/auto-deploy(/request)?/?$"),
    (SECRETS, _W, r"^/v1/outside/[^/]+/(install|approve|keys/.*)$"),
    # people, their credentials and the tokens clients use
    (PEOPLE, _W, r"^/v1/people(/.*)?$"),
    (PEOPLE, _W, r"^/v1/clients(/.*)?$"),
)
_COMPILED = tuple((c, m, re.compile(p)) for c, m, p in _RULES)

# a person managing their own sign-in methods is not "people" in this sense: it is how they get elevated rights at all
_OWN = re.compile(r"^/v1/me/")


def classify(method: str, path: str) -> str | None:
    """The class of a request, or None when it is an ordinary one."""
    if _OWN.match(path):
        return None
    for cls, methods, rx in _COMPILED:
        if method.upper() in methods and rx.match(path):
            return cls
    return None
