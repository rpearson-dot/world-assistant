"""What a module is: one declaration that says everything the core needs to know about a feature.

A module is a feature with an outside source or a job of its own: fuel prices, the bus tracker, flood warnings.
It declares, as data, what it needs (keys, other modules, optional containers), what it adds (routes, scheduled
jobs, assistant tools) and how to describe it on the Setup page. The core reads these declarations and wires
everything; a module never edits the core.

Everything that runs code is named by an import string ("app.modules.floods.floods:router") and imported only when needed, so
a module that is switched off, or one that comes from outside the image, costs nothing until it is used.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# What a cron entry is: arq `cron()` keyword arguments, or a function of the settings that returns them (for
# intervals the user can change).
CronSpec = dict[str, Any] | Callable[[Any], dict[str, Any]]


@dataclass(frozen=True)
class Job:
    """A worker job: where its function is, and when it runs (no cron = started by something else)."""

    func: str  # "app.modules.floods.sources.flood.sync:flood_poll"
    cron: CronSpec | None = None


# Where a module is listed (Setup, Modules, the first-start wizard): a curated list, in this order. A new heading is
# added here on purpose; a module (built in or from outside) must use one of these.
# The one set of groups, in order: the wizard's bundles, Setup and Modules all use it, so a module is found under the same
# words everywhere. (name, what is in it)
GROUPS: dict[str, tuple[str, str]] = {
    "place": ("Around you", "Weather, floods, air, pollen, crime, schools and what is on near a place"),
    "climate": ("Heating and cooling", "Rooms, the thermostat, a heat pump, air conditioning"),
    "energy": ("Energy and solar", "Prices, your supplier, solar, a battery, and when to use power"),
    "car": ("Car and charging", "Your cars, their tax and MOT, fuel prices, a charger at home"),
    "transport": ("Travel", "Roads, trains and buses, and what is wrong on your trips"),
    "meals": ("Shopping and meals", "The shopping list, menus, recipes and the wishlist"),
    "household": ("Household and post", "Recurring jobs, the shared inbox, scanned post and the archive"),
    "network": ("Your network", "The devices on your network and what they do"),
    "who": ("Who is behind it", "Who runs a company, website or place, and how it all connects"),
    "bikes": ("Bikes", "Your bikes' parts, their wear and what is due"),
    "home": ("In the home", "Other things in the home"),  # built-ins moved to the groups above in SDK 17; outside modules may use it
    "service": ("Services", "What the rest runs on"),
    "data": ("Other data", "Data that fits nowhere else"),
}
CATEGORIES: dict[str, str] = {k: name for k, (name, _) in GROUPS.items()}


@dataclass(frozen=True)
class Module:
    id: str
    name: str
    unlocks: str  # one line: what it gives you
    category: str = "data"  # one of CATEGORIES
    core: bool = False  # always on, cannot be switched off
    # An install is not working until this is set up (a core module that must be configured, such as the MQTT broker).
    # Everything else is optional: Setup folds the optional list away and the command-line walk stops once the required
    # are ready (SDK 7).
    required: bool = False
    # keys
    keys: tuple[str, ...] = ()  # secret names; empty = needs no key
    more_keys: tuple[
        str, ...
    ] = ()  # shown with the keys on the Modules page, but not needed to count as set up
    # Outside sources that need no key but can still be switched off, or paused when they refuse us for asking too often
    # (app/feeds.py FEEDS names them): shown beside the keys on the Modules page.
    feeds: tuple[str, ...] = ()
    # Buttons on the Modules page: (label, POST path). The call returns quickly; a long job runs in the background and its result
    # shows as the job's last run.
    actions: tuple[tuple[str, str], ...] = ()
    any_key: bool = False  # one of the keys is enough
    key_optional: bool = False  # works without, better with
    extra_ready: tuple[str, ...] = ()  # settings attributes that count as "set up" too
    # status
    jobs: tuple[str, ...] = ()  # job_run names; empty = asked live, no stored runs
    occasional: tuple[
        str, ...
    ] = ()  # of those, ones that run only at times (a window, a season): not watched for going quiet
    switch: str = ""  # settings attribute that turns the poll on
    settings: str = ""  # its page with settings blocks (data-setup), shown alone at <page>?settings=1 (SDK 19)
    link: str = ""
    note: str = ""
    # a key (or feed) whose switch shows the note: while it is switched off the note is not shown
    note_feed: str = ""
    listed: bool = True  # shown on the Setup list as a data source
    # what it adds
    routers: tuple[str, ...] = ()  # import strings of APIRouters
    prefixes: tuple[str, ...] = ()  # URL path prefixes that go dark when it is switched off
    worker: tuple[Job, ...] = ()
    tools: tuple[str, ...] = ()  # assistant (MCP) tool names
    # Its pages as tabs of a menu section: (section, page id, path, label), e.g. ("bus", "buslog", "/buslog", "Route log").
    # The section is a menu page's id; its own page stays the first tab.
    tabs: tuple[tuple[str, str, str, str], ...] = ()
    sdk: int = 1  # the module SDK version it was written for (app/modules/sdk.py: SDK_VERSION)
    # "ignore": does not care who is acting (the default). "aware": may ask app.people who is acting, and use or ignore the
    # answer. Either way a module keeps no user details of its own: at most the opaque person id (docs/module-sdk.md).
    people: str = "ignore"
    # Who may view and who may change each of its things (SDK 8; app/access.py). Keyed "tool:name", "page:/path", "key:name",
    # "setting:name", "act:name"; the value is (view, change). Anything not listed gets the ordinary default (everyone can view,
    # `configure` to change); its keys are never shown. Declared now, enforced when people and elevated rights are built.
    access: dict[str, tuple[str, str]] = field(default_factory=dict, compare=False)
    # What it does on its own in the real world, one entry each: (what it does, where it is switched, what it starts as,
    # "shadow" or "off"). The Modules page lists them in one place, and changing their switch is house-critical (SDK 8).
    acts: tuple[tuple[str, str, str], ...] = ()
    # House settings it reads (app/house.py): it says which so the boundary test can hold it to them.
    house: tuple[str, ...] = ()
    # What it plugs into the core, by extension point: {"assistant.tools": "app.modules.crime.tools:TOOLS"}. The
    # points are listed in docs/module-sdk.md; the core asks the registry (provided, provider), never the module.
    provides: dict[str, str] = field(default_factory=dict, compare=False)
    # how it relates to the rest
    needs: tuple[str, ...] = ()  # module ids it cannot work without
    uses: tuple[
        str, ...
    ] = ()  # module ids whose code it may use when they are there (it must cope without them)
    services: tuple[str, ...] = ()  # optional containers: compose file names
    coverage: tuple[str, ...] = ()  # region words ("london"); empty = everywhere
    area: tuple[float, float, float, float] | None = (
        None  # (min lat, min lon, max lat, max lon) of its coverage
    )
    # what it does with data (app/modules/flows.py explains each; the Setup page and the README show them)
    role: str = ""  # source | processor | output
    reads: tuple[
        str, ...
    ] = ()  # outside services, devices, Home Assistant (modules it uses are added from needs/uses)
    gives: tuple[
        str, ...
    ] = ()  # Home Assistant entities, notifications (pages and tools are added from tabs/tools)
    controls: tuple[str, ...] = ()  # what it changes in the real world; empty for most
    source: str = "builtin"  # builtin | the distribution name of an outside package
    extra: dict[str, Any] = field(default_factory=dict, compare=False)

    def covers(self, lat: float, lon: float, regions: list[str]) -> bool:
        """Is a place inside what this module covers? Everywhere-modules cover everything."""
        if not self.coverage and self.area is None:
            return True
        if self.area is not None:
            s, w, n, e = self.area
            if s <= lat <= n and w <= lon <= e:
                return True
        names = " ".join(regions).lower()
        return any(word in names for word in self.coverage)
