"""Look shared by the browser pages: one stylesheet and one nav bar. Static text only."""

from __future__ import annotations

import functools
import html
import json

from starlette.requests import HTTPConnection

from app import themes
from app.localnet import HIDE_TOKEN_BOX, PAGE_SNIPPET, page_without_token
from app.view import View

BASE_CSS = (
    themes.css()
    + """
  [hidden] { display: none !important; }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); background-image: var(--page); background-attachment: fixed; color: var(--ink); font: 15px/1.5 var(--font); }
  main { max-width: 960px; margin: 0 auto; padding: 16px; }
  h1, h2, h3 { font-family: var(--font-head); } h1 { font-size: 22px; margin: 4px 0 12px; font-weight: var(--head-weight); }
  h2 { font-size: 13px; text-transform: var(--h2-case); letter-spacing: var(--h2-track); color: var(--dim); margin: 0 0 10px; font-weight: 600; }
  .bar { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; }
  a { color: var(--link); } a:visited { color: var(--link-done); }
  input, select, button, textarea { font: inherit; color: inherit; background: var(--field); border: var(--frame) solid var(--line);
    box-shadow: var(--sink); border-radius: var(--radius-sm); padding: 8px 10px; }
  input[type=password] { flex: 1 1 220px; min-width: 0; }
  button { cursor: pointer; background: var(--card); box-shadow: var(--raise); } button:active { box-shadow: var(--sink); } button.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); font-weight: 600; }
  button.link { border: 0; background: none; color: var(--accent); padding: 0 4px; box-shadow: none; }
  .card { background: var(--panel); -webkit-backdrop-filter: var(--panel-blur); backdrop-filter: var(--panel-blur); border: var(--frame) solid var(--line); box-shadow: var(--raise); border-radius: var(--radius); padding: 16px; margin-bottom: 14px; }
  .hero { display: flex; gap: 14px; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; }
  .hero .say { font-size: 20px; font-weight: 650; line-height: 1.3; flex: 1 1 320px; }
  .pill { display: inline-block; padding: 2px 10px; border-radius: var(--pill); font-size: 13px; font-weight: 600; background: var(--chip); color: var(--dim); }
  .pill.on { background: var(--good-bg); color: var(--good); }
  .grid { display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); }
  .next { display: flex; flex-wrap: wrap; gap: 10px; }
  .stop { flex: 1 1 130px; background: var(--chip); border-radius: var(--radius); padding: 10px 12px; }
  .stop .name { font-size: 13px; color: var(--dim); } .stop .mins { font-size: 26px; font-weight: 700; line-height: 1.15; }
  .stop .more { font-size: 13px; color: var(--dim); }
  table { width: 100%; border-collapse: collapse; } th { text-align: left; font-size: 12px; color: var(--dim); font-weight: 600; }
  th, td { padding: 6px 6px; border-bottom: 1px solid var(--line); } tr:last-child td { border-bottom: 0; }
  .dim { color: var(--dim); font-size: 13px; } .err { color: var(--bad); } .ok { color: var(--good); font-weight: 600; }
  .badge { padding: 1px 8px; border-radius: 6px; font-size: 12px; font-weight: 600; }
  .badge.good { background: var(--good-bg); color: var(--good); } .badge.warn { background: var(--warn-bg); color: var(--warn); }
  .badge.bad { background: var(--bad-bg); color: var(--bad); }
  .meter { height: 8px; border-radius: 4px; background: var(--chip); overflow: hidden; min-width: 80px; }
  .meter > span { display: block; height: 100%; background: var(--good); }
  .meter.low > span { background: var(--warn); } .meter.bad > span { background: var(--bad); }
  .form { display: grid; gap: 12px; } .form label { display: grid; gap: 4px; font-weight: 600; font-size: 14px; }
  .form label span.hint { font-weight: 400; color: var(--dim); font-size: 13px; }
  .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; } .row > * { flex: 0 1 auto; }
  .chips { display: flex; gap: 6px; flex-wrap: wrap; } .chip { background: var(--chip); border-radius: var(--pill); padding: 2px 6px 2px 12px; font-size: 14px; }
  textarea { width: 100%; font: 13px/1.4 ui-monospace, monospace; min-height: 160px; }
  details > summary { cursor: pointer; font-weight: 600; } .hidden { display: none; }
  /* settings: blocks marked data-setup are not on the everyday page. /page?settings=1 (reached from the module's row in
     Modules) shows the same page with only those */
  body:not(.setmode) [data-setup], body:not(.setmode) #setup { display: none !important; }
  body.setmode main > *:not(header):not(nav):not(h1):not(.err):not(#msg):not(#setup):not(#wa-stranger):not(.setlink) { display: none !important; }
  .setlink { margin: 18px 0 0; font-size: 14px; } body.setmode .setlink { margin: 0 0 14px; }
  /* app shell: the tabs along the top on wide screens, along the bottom on phones; the pages of the current tab in a row */
  .appbar { position: sticky; top: 0; z-index: 2000; display: flex; align-items: center; gap: 12px; margin: -16px -16px 12px;
    padding: calc(8px + env(safe-area-inset-top)) 16px 8px; background: var(--bar); color: var(--bar-ink);
    backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); border-bottom: 1px solid var(--line); }
  .brand { display: flex; align-items: center; gap: 8px; color: var(--bar-ink); text-decoration: none; font-weight: 700; white-space: nowrap; }
  .brand img { border-radius: var(--radius-sm); }
  nav.tabs { display: flex; gap: 2px; flex-wrap: wrap; flex: 1; }
  nav.tabs a, nav.tabs button { display: flex; align-items: center; gap: 6px; color: var(--bar-dim); box-shadow: none; text-decoration: none; padding: 5px 10px;
    border-radius: var(--pill); font-size: 14px; font-weight: 600; border: 0; background: none; }
  nav.tabs svg { width: 18px; height: 18px; }
  nav.tabs a:hover { background: var(--bar-here); } nav.tabs a.here { background: var(--bar-here); color: var(--bar-ink); }
  nav.grouprow[hidden] { display: none !important; }
  nav.grouprow { display: flex; gap: 4px; flex-wrap: wrap; margin: 0 0 8px; padding-bottom: 8px; border-bottom: 1px solid var(--line); }
  nav.grouprow a { display: flex; align-items: center; gap: 6px; padding: 5px 12px; border-radius: var(--pill); color: var(--dim);
    text-decoration: none; font-size: 14px; font-weight: 600; }
  nav.grouprow svg { width: 16px; height: 16px; }
  nav.grouprow a:hover { background: var(--chip); } nav.grouprow a.here { background: var(--chip); color: var(--ink); }
  nav.subtabs { display: flex; gap: 4px; flex-wrap: wrap; margin: 4px 0 12px; }
  nav.subtabs a { padding: 6px 14px; border-radius: var(--pill); color: var(--dim); text-decoration: none; background: var(--card);
    border: 1px solid var(--chip); font-size: 14px; }
  nav.subtabs a.here { background: var(--chip); color: var(--ink); font-weight: 600; }
  .who { margin-left: auto; color: var(--bar-dim); font-size: 13px; font-weight: 600; text-decoration: none; white-space: nowrap; padding: 6px 4px; }
  @media (max-width: 760px) {
    /* a backdrop filter would make the header the box a fixed child is placed in: keep it plain here */
    .appbar { position: sticky; z-index: 2000; backdrop-filter: none; -webkit-backdrop-filter: none; background: var(--bar-solid); }
    .brand span { font-size: 16px; }
    nav.tabs { position: fixed; left: 0; right: 0; bottom: 0; z-index: 2000; flex-wrap: nowrap; gap: 0; background: var(--bar-solid);
      border-top: 1px solid var(--line); padding: 4px 4px calc(4px + env(safe-area-inset-bottom)); }
    nav.tabs a { flex: 1 1 0; min-width: 0; flex-direction: column; gap: 2px; padding: 6px 2px; font-size: 12px; border-radius: var(--radius-sm); }
    nav.tabs svg { width: 22px; height: 22px; }
    body.app { padding-bottom: calc(76px + env(safe-area-inset-bottom)) !important; }
    nav.grouprow, nav.subtabs { flex-wrap: nowrap; overflow-x: auto; -webkit-overflow-scrolling: touch; scrollbar-width: none; }
    nav.grouprow a, nav.subtabs a { white-space: nowrap; flex: none; padding-top: 9px; padding-bottom: 9px; }
    h1 { font-size: 20px; }
    .card { padding: 14px; }
    input, select, button, textarea { font-size: 16px; }  /* no zoom-on-focus on iPhone */
    th, td { padding: 6px 4px; }
  }
  .muted { color: var(--dim); } .late { color: var(--bad); font-weight: 600; }
  h3 { font-size: 14px; margin: 14px 0 4px; color: var(--dim); }
  .card h2 .push { float: right; } .scroll { overflow-x: auto; }
  .row label, .fields label { display: grid; gap: 2px; font-size: 13px; color: var(--dim); font-weight: 600; }
  .row label.tick { display: inline-flex; align-items: center; gap: 6px; align-self: end; padding-bottom: 8px; }
  .row label.tick input { width: auto; }
  .checks label { display: inline-flex; flex-direction: row; align-items: center; gap: 5px; margin: 3px 14px 3px 0;
    color: var(--ink); font-weight: 400; font-size: 14px; }
  .checks input { padding: 0; }
  .best { border-color: var(--good); background: var(--good-bg); } .best h2 { color: var(--good); }
  .cmp p { margin: 3px 0; } .cmp .big { font-weight: 650; }
  form.row { margin: 0 0 8px; }
  td button { padding: 3px 10px; font-size: 13px; }
  pre { background: var(--chip); padding: 12px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; border-radius: var(--radius-sm); }
"""
)

# Every page, in the order the navigation shows them. "main" ones are on the phone's bottom tab bar; the rest
# are behind More. Icons are simple 24px line drawings, drawn here (no icon font, nothing from outside).
ICONS = {
    "activity": '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3 6 1.3 1.3L7 4.7M3 12l1.3 1.3L7 10.7M3 18l1.3 1.3L7 16.7"/>',
    "apps": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
    "bus": '<rect x="4" y="3" width="16" height="15" rx="3"/><path d="M4 11h16M8 21v-3M16 21v-3"/><circle cx="8" cy="14.5" r="1"/><circle cx="16" cy="14.5" r="1"/>',
    "train": '<rect x="5" y="3" width="14" height="14" rx="4"/><path d="M5 10h14M8 21l2-4M16 21l-2-4"/><circle cx="9" cy="13.5" r="1"/><circle cx="15" cy="13.5" r="1"/>',
    "map": '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/>',
    "fuel": '<path d="M5 21V5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v16M3 21h14M5 10h10"/><path d="M15 8h2l2 2v7a1.5 1.5 0 0 1-3 0v-3h-1"/>',
    "energy": '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
    "events": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "pollen": '<circle cx="12" cy="12" r="3"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.9 2.9M15.5 15.5l2.9 2.9M5.6 18.4l2.9-2.9M15.5 8.5l2.9-2.9"/>',
    "vehicles": '<path d="M5 17h14v-5l-2-5H7l-2 5v5z"/><path d="M5 12h14"/><circle cx="8" cy="17" r="1.6"/><circle cx="16" cy="17" r="1.6"/>',
    "shopping": '<path d="M3 9h18l-2 11H5L3 9z"/><path d="M8 9l3-6M16 9l-3-6M9 13v4M15 13v4"/>',
    "places": '<path d="M12 21s-7-6.1-7-11.5A7 7 0 0 1 19 9.5C19 14.9 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "graph": '<circle cx="5" cy="6" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><circle cx="12" cy="10" r="2"/><path d="M6.7 7l3.6 2M17.3 7l-3.6 2M12 12v4"/>',
    "ha": '<path d="M3 11 12 4l9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-5h4v5"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "wishlist": '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>',
    "here": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/><circle cx="12" cy="12" r="7"/>',
    "bikes": '<circle cx="6" cy="16" r="4"/><circle cx="18" cy="16" r="4"/><path d="M6 16l4-8h5l3 8M10 8l2 8h-6M14 5h3"/>',
    "outdoors": '<path d="M3 20 12 4l9 16z"/><path d="M12 4v16M9 20l3-5 3 5"/>',
    "aircon": '<rect x="3" y="5" width="18" height="8" rx="2"/><path d="M6 10h12"/><path d="M8 16c0 1.5-1 2-1 3M12 16c0 1.5-1 2-1 3M16 16c0 1.5-1 2-1 3"/>',
    "network": '<circle cx="12" cy="5" r="2"/><circle cx="5" cy="19" r="2"/><circle cx="19" cy="19" r="2"/><path d="M12 7v5M12 12 6 17.5M12 12l6 5.5"/>',
    "mqtt": '<circle cx="12" cy="12" r="2"/><path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M5.5 5.5a9 9 0 0 0 0 13M18.5 5.5a9 9 0 0 1 0 13"/>',
    "household": '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9l2 2 4-4M8 15h8"/>',
    "inbox": '<path d="M3 13l3-8h12l3 8v6H3v-6z"/><path d="M3 13h5l1 3h6l1-3h5"/>',
    "scan": '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M3 12h18"/>',
    "life": '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M12 18s-3-1.8-3-4a1.7 1.7 0 0 1 3-1 1.7 1.7 0 0 1 3 1c0 2.2-3 4-3 4z"/>',
    "card": '<path d="M4 6.5 12 4v16l-8-2.5z"/><path d="M12 4h8v16h-8"/><path d="M16 14s-2-1.3-2-2.8a1.1 1.1 0 0 1 2-.6 1.1 1.1 0 0 1 2 .6c0 1.5-2 2.8-2 2.8z"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4l2-2z"/><path d="M10 21h4"/>',
    "logs": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
}  # fmt: skip

PAGES = (  # (id, path, label, icon, on the phone's tab bar)
    ("bus", "/bus", "Buses", "bus", True),
    ("trains", "/trains", "Trains", "train", True),
    ("map", "/map", "Map", "map", True),
    ("here", "/here", "Here", "here", False),
    ("fuel", "/fuel", "Fuel", "fuel", True),
    ("energy", "/energy", "Energy", "energy", False),
    ("events", "/events", "Events", "events", False),
    ("environment", "/environment", "Environment", "pollen", False),
    ("places", "/places", "Places", "places", False),
    ("vehicles", "/vehicles", "Vehicles", "vehicles", False),
    ("home", "/home", "Home", "ha", False),
    ("activity", "/activity", "Activity", "activity", False),
    ("apps", "/apps", "Apps", "apps", False),
    ("household", "/household", "Tasks", "household", False),
    ("inbox", "/inbox", "Inbox", "inbox", False),
    ("scans", "/scans", "Scans", "scan", False),
    ("cards", "/cards", "Cards", "card", False),
    ("rooms", "/rooms", "Rooms", "aircon", False),
    ("networking", "/networking", "Networking", "network", False),
    ("bikes", "/bikes", "Bikes", "bikes", False),
    ("shopping", "/shopping", "Shopping", "shopping", False),
    ("wishlist", "/wishlist", "Wishlist", "wishlist", False),
    ("recipes", "/recipes", "Recipes", "shopping", False),
    ("menus", "/menus", "Menus", "shopping", False),
    ("nutrition", "/nutrition", "Nutrition", "shopping", False),
    ("properties", "/properties", "Properties", "household", False),
    ("graph", "/graph", "Graph", "graph", False),
    ("ha", "/ha", "Home Assistant", "ha", False),
    ("logs", "/logs", "Logs", "logs", False),
    ("people", "/people", "People", "settings", False),
    ("notifications", "/notifications", "Notifications", "bell", False),
    ("settings", "/settings", "Modules", "settings", False),
)


# The menu: a tab each, and the pages of the tab you are in as a row below. Everyone has the first four; Admin is only for an
# administrator (app/view.py).
GROUPS = (  # (id, label, icon, page ids)
    ("home", "Home", "ha", ("home", "rooms", "energy", "activity", "apps")),
    ("tasks", "Tasks", "household", ("household", "inbox", "scans", "cards", "properties")),
    ("food", "Food", "shopping", ("shopping", "menus", "recipes", "nutrition", "wishlist")),
    ("out", "Out", "places", ("here", "bus", "trains", "map", "environment", "events", "fuel", "vehicles", "bikes", "graph")),
    ("admin", "Admin", "settings", ("settings", "logs", "ha", "people", "notifications", "places", "networking")),
)
# Admin pages reached from Modules (its System tab, or the module's own row) rather than from the menu: Modules stays lit.
UNDER_MODULES = ("ha", "people", "notifications", "places", "networking")
# Pages a person may add to their own menu (/menu): not everyone uses them.
EXTRAS = ("inbox", "scans", "cards", "properties", "nutrition", "wishlist", "fuel", "vehicles", "bikes", "graph")
# Tabs within a page that are for working out why, not for every day: only an administrator is shown them.
ADMIN_TABS = frozenset({"buslog", "solar", "sunsynk", "energyflow", "planner", "tariffs", "roomplan", "env-overflows"})
GROUP_OF = {pid: g[0] for g in GROUPS for pid in g[3]}


# Pages that are parts of another: not in the menu themselves, but tabs along the top of their section, which the menu
# shows as current while one of them is open.
SECTIONS = {"shopping": (("shopping", "/shopping", "List"), ("outdoors", "/outdoors", "Outdoors")),
            "environment": (("environment", "/environment", "Air"), ("pollen", "/pollen", "Pollen"),
                            ("floods", "/environment/floods", "Floods and rivers"), ("env-tides", "/environment/tides", "Tides"),
                            ("env-overflows", "/environment/overflows", "Overflows")),
            # Networking: an overview, then the pages the modules add (devices, Ubiquiti, Pi-hole, discovery); a tab whose
            # module is off is dropped by _subnav.
            "networking": (("networking", "/networking", "Overview"),)}  # fmt: skip
# Pages that are part of another page: they keep it lit (Heating, the heat pump and air conditioning are sections of the
# Rooms page, and open on their own from it).
PART_OF = {"nest": "rooms", "ecodan": "rooms", "aircon": "rooms", "epaper": "home"}
# The tabs a module declares (Module.tabs) join their section; a section that had none starts with its menu page,
# whose label becomes the first tab ("Tracker" for the buses).
_FIRST = {"bus": "Tracker"}


def _module_tabs() -> None:
    from app.modules import registry

    menu = {pid: (path, label) for pid, path, label, _icon, _main in PAGES}
    for m in registry.modules():
        for section, pid, path, label in m.tabs:
            if section not in SECTIONS:
                if section not in menu:
                    continue
                SECTIONS[section] = (
                    (section, menu[section][0], _FIRST.get(section, menu[section][1])),
                )
            if all(p != pid for p, _, _ in SECTIONS[section]):
                SECTIONS[section] = (*SECTIONS[section], (pid, path, label))


_module_tabs()
SECTION_OF = {pid: sec for sec, parts in SECTIONS.items() for pid, _, _ in parts}
SECTION_OF.update({pid: SECTION_OF.get(tab, tab) for pid, tab in PART_OF.items()})


def _switched_on(pid: str) -> bool:
    """A part whose module is switched off (at /modules) is left out of its section's tabs."""
    try:
        from app.modules import registry, selection

        mods = list(registry.modules())
        if pid not in {m.id for m in mods}:
            return True
        return pid in selection.enabled_ids(mods, selection._cache["sel"])
    except Exception:  # noqa: BLE001 - the tabs must never be why a page fails
        return True


# What a page shows when another page embeds it (?embed=1): no menu and no title, and it tells the page around it how tall
# it is, so the Climate page can show several pages as sections.
EMBED = (
    "<style>.appbar,nav.subtabs,main>h1{display:none!important}body.app{padding-top:0!important}"
    "main{padding-top:0!important;margin-top:0!important}</style>"
    "<script>(function(){function h(){try{parent.postMessage({wa_h:document.documentElement.offsetHeight,"
    "p:location.pathname},location.origin)}catch(e){}}"
    "addEventListener('load',h);if(window.ResizeObserver)new ResizeObserver(h).observe(document.body);"
    "setInterval(h,1500)})()</script>"
)


def _subnav(here: str, admin: bool = True) -> str:
    sec = SECTION_OF.get(here)
    cur = PART_OF.get(here, here)
    parts = [
        p for p in SECTIONS.get(sec or "", ()) if p[0] == sec or p[0] == cur or (_switched_on(p[0]) and (admin or p[0] not in ADMIN_TABS))
    ]
    if len(parts) < 2:
        return ""  # nothing else in the section is on: no tabs
    return (
        f'<nav class="subtabs" aria-label="{sec.capitalize() if sec else ""}">'
        + "".join(
            f'<a href="{path}"{' class="here" aria-current="page"' if pid == cur else ""}>{label}</a>'
            for pid, path, label in parts
        )
        + "</nav>"
    )


def _icon(name: str) -> str:
    return (f'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')  # fmt: skip


def _link(page: tuple[str, str, str, str, bool]) -> str:
    pid, path, label, icon, main = page
    return f'<a href="{path}" data-p="{pid}"{" data-main" if main else ""}>{_icon(icon)}<span>{label}</span></a>'


def _page(pid: str) -> tuple[str, str, str, str, bool]:
    return next(p for p in PAGES if p[0] == pid)


# Menu pages that no module owns: the product they belong to ("shared" and "core" pages are always shown).
PAGE_PRODUCT = {"home": "world-assistant", "networking": "world-assistant", "ha": "world-assistant",
                "map": "shared", "places": "shared", "settings": "core"}  # fmt: skip


@functools.cache
def _page_owner() -> dict[str, str]:
    """Menu page -> the module that serves it (by its path). Fixed for the life of the process."""
    try:
        from app.modules import registry

        pref = sorted(((p, m.id) for m in registry.modules() for p in m.prefixes if not p.startswith("re:")),
                      key=lambda x: -len(x[0]))  # fmt: skip
    except Exception:  # noqa: BLE001 - the menu must never be why a page fails
        return {}
    return {pid: next((m for p, m in pref if path == p or path.startswith(p + "/")), "") for pid, path, *_ in PAGES}


def shown_pages(on: frozenset[str] | None, products: tuple[str, ...]) -> frozenset[str]:
    """The menu pages to show: a page whose module is switched off, or of a product this install does not run, is left
    out. With nothing known (on is None) every page is shown, as before."""
    if on is None:
        return frozenset(p[0] for p in PAGES)
    owner = _page_owner()
    out = set()
    for pid, *_ in PAGES:
        mod = owner.get(pid)
        if mod:
            if mod in on:
                out.add(pid)
        elif PAGE_PRODUCT.get(pid, "core") in ("core", "shared", *products):
            out.add(pid)
    return frozenset(out)


def for_view(shown: frozenset[str], view: View, front: frozenset[str] = frozenset()) -> frozenset[str]:
    """The pages of `shown` in this person's menu: no Admin unless they are one, and only the optional pages they added.
    `front`: the front door of a product installed on its own, which is never optional."""
    out = set(shown)
    if not view.admin:
        out -= set(next(g[3] for g in GROUPS if g[0] == "admin"))
    if not view.apps:
        out.discard("apps")
    if view.extras is not None:
        out -= set(EXTRAS) - view.extras - front
    return frozenset(out)


def _groups(shown: frozenset[str]) -> tuple[str, str]:
    """The tabs, and the row of pages under each (shown for the current tab only). A tab with none of its pages shown is left
    out; it opens its first page that is."""
    top, rows = [], []
    for gid, label, icon, pids in GROUPS:
        pids = tuple(p for p in pids if p in shown)
        if not pids:
            continue
        first = _page(pids[0])
        top.append(f'<a href="{first[1]}" data-g="{gid}">{_icon(icon)}<span>{label}</span></a>')
        row = [p for p in pids if p not in UNDER_MODULES]
        if len(row) > 1:
            rows.append(f'<nav class="grouprow" data-g="{gid}" aria-label="{label}" hidden>' + "".join(_link(_page(p)) for p in row) + "</nav>")
    return "".join(top), "".join(rows)


def build_nav(shown: frozenset[str], brand: str = "World Assistant") -> str:
    top, rows = _groups(shown)
    return (
        f'<header class="appbar"><a class="brand" href="/" aria-label="{brand}">'
        f'<img src="/static/app/icon-192.png" alt="" width="28" height="28"><span>{brand}</span></a>'
        '<nav class="tabs" aria-label="Sections">' + top + "</nav><!--WHO--></header>"
        + rows
        + "<script>(()=>{"
        "document.querySelectorAll('nav.grouprow:not([hidden]) .here').forEach(a=>{const r=a.parentElement;r.scrollLeft=a.offsetLeft-r.clientWidth/2+a.clientWidth/2});"
        "if('serviceWorker' in navigator&&isSecureContext)navigator.serviceWorker.register('/sw.js').catch(()=>{});})()</script>"
    )


NAV = build_nav(frozenset(p[0] for p in PAGES))
_NAV_CACHE: dict[tuple[frozenset[str], str], str] = {}


def installed_pages() -> tuple[frozenset[str], frozenset[str], str]:
    """(the pages whose modules and products are on, the front door of a product installed on its own, the name in the bar)."""
    front: frozenset[str] = frozenset()
    try:
        from app.products import installed

        got = installed()
        prods = tuple(p.id for p in got)
        brand = got[0].name if len(got) == 1 else "World Assistant"
        if "world-assistant" not in prods:
            front = frozenset(pid for pid, path, *_ in PAGES if path in {p.home for p in got})
    except Exception:  # noqa: BLE001
        prods, brand = (), "World Assistant"
    on = modules_on()
    return shown_pages(frozenset(on) if on is not None else None, prods), front, brand


def current_nav(view: View | None = None) -> str:
    """The menu for this install and this person: the pages of the modules and products that are on, under the product's name
    when it runs only one."""
    pages, front, brand = installed_pages()
    shown = for_view(pages, view or View(), front)
    key = (shown, brand)
    if key not in _NAV_CACHE:
        if len(_NAV_CACHE) > 64:
            _NAV_CACHE.clear()
        _NAV_CACHE[key] = build_nav(shown, brand)
    return _NAV_CACHE[key]


def _path(request: HTTPConnection) -> str:
    return str(getattr(getattr(request, "url", None), "path", "/"))


def _stranger(path: str) -> str:
    """On a page nobody may read without a token (not the home network, nor Tailscale's own address): where to go instead."""
    from app.notify_jobs import page_link

    there = page_link(path)
    go = f'<a href="{html.escape(there, quote=True)}">Open it on Tailscale</a>' if there else "Open it on its Tailscale address"
    return (
        '<p id="wa-stranger" class="card" hidden>World Assistant does not recognise this address or device, so it shows nothing here. '
        + go + ' or <a href="/signin">sign in with a token</a>.</p>'
        "<script>try{if(!sessionStorage.getItem('wa_token'))document.getElementById('wa-stranger').hidden=false}catch(e){}</script>"
    )  # fmt: skip


def who_link(view: View, path: str = "/") -> str:
    """The corner of the bar: your name (to your own menu), or how to get your own view when it cannot be told who you are."""
    if view.why == "known":
        return f'<a class="who" href="/menu">{html.escape(view.name)}</a>'
    if view.why == "unmatched":
        return '<a class="who" href="/people" title="Your Tailscale login is not in People, so you may look but not change">Read only: not recognised</a>'
    if view.why == "unknown":
        from app.notify_jobs import page_link

        there = page_link(path) or "/signin"
        return f'<a class="who" href="{html.escape(there, quote=True)}" title="It cannot tell who you are at this address, so you may look but not change. The Tailscale address knows you.">Read only: sign in</a>'
    return ""


SETUP_JS = (
    "<script>(function(){var m=[].slice.call(document.querySelectorAll('[data-setup]'));if(!m.length)return;"
    "var main=document.querySelector('main')||document.body,on=document.body.classList.contains('setmode');"
    "var u=new URL(location.href);on?u.searchParams.delete('settings'):u.searchParams.set('settings','1');"
    "var g=document.createElement('div');g.id='setup';m.forEach(function(e){g.appendChild(e);"
    # nothing to unfold when it is all you came for
    "if(e.tagName==='DETAILS')e.open=true;else if(e.children.length===1&&e.children[0].tagName==='DETAILS')e.children[0].open=true});main.appendChild(g);"
    "var h1=main.querySelector('h1'),name=h1?h1.textContent:'the page';"
    "function link(t,h,warn){var p=document.createElement('p'),a=document.createElement('a');p.className='setlink'+(warn?' card':'');"
    "if(warn)p.append(warn+' ');a.textContent=t;a.href=h;p.append(a);return p}"
    "var can=(!window.WA||WA.admin!==false)&&u.searchParams.get('embed')!=='1';"
    "if(on){if(h1){h1.textContent=name+' settings';h1.after(link('Back to '+name,u.pathname+u.search))}}"
    "else if(can)main.append(link(name+' settings',u.pathname+u.search));"
    # a page calls waSetup() when it has nothing to show yet, and setting it up is the next step
    "var said=false;window.waSetup=function(o){if(on||said||o===false)return;said=true;"
    "var c=can?link('Set it up',u.pathname+u.search,'Nothing here yet.'):null;if(c&&h1)h1.after(c)};"
    # a link to something inside the settings opens them
    "function h(){var x=location.hash.slice(1).replace(/[^\\w-]/g,'');if(!x)return;var e=g.querySelector('#'+x);if(!e)return;"
    "if(on)e.scrollIntoView();else if(can)location.replace(u.pathname+u.search+'#'+x)}"
    "h();addEventListener('hashchange',h)})()</script>"
)

HEAD = (
    '<link rel="manifest" href="/manifest.webmanifest"><meta name="theme-color" content="'
    + themes.BRAND
    + '">'
    '<link rel="icon" href="/static/app/icon-192.png"><link rel="apple-touch-icon" href="/static/app/apple-touch-icon.png">'
    '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
    '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
    '<meta name="apple-mobile-web-app-title" content="World Assistant">' + themes.HEAD_SCRIPT
)


def modules_on() -> list[str] | None:
    """The modules switched on, for a page to show or hide a control that needs another module (window.WA_ON). None when
    it cannot be told: a page then shows the control, as before."""
    try:
        from app.modules import registry, selection

        return sorted(selection.enabled_ids(list(registry.modules()), selection._cache["sel"]))
    except Exception:  # noqa: BLE001 - never why a page fails
        return None


# What went wrong, in words, where the server gave no reason of its own; and for a request that never got an answer, in place
# of the browser's "Failed to fetch". One being stopped on purpose (AbortError) is left as it is.
WORDS_JS = (
    "WA.words=function(n){return({401:'World Assistant does not know you here. Open it from its Tailscale address.',"
    "403:'You can look at this, but not change it.',404:'That is no longer there. Reload the page.',409:'Something else is being done to this just now. Try again in a moment.',"
    "413:'That is too large.',422:'Something there was not filled in as expected. Check it and try again.',429:'That was asked for too often. Wait a minute and try again.',"
    "502:'Something World Assistant relies on did not answer. Try again in a minute.',503:'World Assistant is not ready. Try again in a minute.',504:'That took too long. Try again in a minute.'"
    "})[n]||'Something went wrong in World Assistant. Try again; if it keeps happening, the reason is under Admin, Logs.'};"
    # a reason the server gave, as it gave it; its list of what was filled in wrongly; else what the number means
    "WA.said=function(d,n){return typeof d==='string'&&d?d:Array.isArray(d)&&d.length?d.map(function(x){return x.msg||''}).filter(Boolean).join('; ')||WA.words(n):WA.words(n)};"
    "if(!WA.fetch){WA.fetch=window.fetch;window.fetch=function(){return WA.fetch.apply(window,arguments).catch(function(e){"
    "throw e&&e.name==='TypeError'?new Error('World Assistant did not answer. Check your connection (Tailscale, if you are out) and try again.'):e})}}"
)


def on_script(admin: bool = True) -> str:
    """window.WA_ON (the modules switched on) and WA.has(id): true when the module is on, or when it cannot be told."""
    on = modules_on()
    return ("<script>window.WA_ON=" + json.dumps(on) + ";window.WA=window.WA||{};"
            "WA.has=function(m){return !window.WA_ON||window.WA_ON.indexOf(m)>=0};"
            "WA.admin=" + ("true" if admin else "false") + ";" + WORDS_JS + "</script>")  # fmt: skip


def themed(page: str, here: str, request: HTTPConnection | None = None) -> str:
    """Fill the style, head and nav placeholders of a page. From the local network, the token box goes away."""
    sec = SECTION_OF.get(here, here)
    view: View = getattr(getattr(request, "state", None), "wa_view", None) or View()
    asked = getattr(request, "query_params", None) or {}
    # its settings, which are part of Admin; someone known not to be an administrator gets the everyday page
    setmode = asked.get("settings") == "1" and "data-setup" in page and not (view.why == "known" and not view.admin)
    top = "settings" if sec in UNDER_MODULES or setmode else sec
    nav = current_nav(view).replace(f'data-p="{top}"', f'class="here" aria-current="page" data-p="{top}"')
    group = GROUP_OF.get(top)
    if group:  # its tab is lit, and its row of pages opens below
        label = next(g[1] for g in GROUPS if g[0] == group)
        nav = nav.replace(f'data-g="{group}"><svg', f'class="here" aria-current="true" data-g="{group}"><svg', 1)
        nav = nav.replace(f'data-g="{group}" aria-label="{label}" hidden>', f'data-g="{group}" aria-label="{label}">', 1)
    if view.why != "open" and request is not None:
        nav = nav.replace("<!--WHO-->", who_link(view, _path(request)), 1)
    nav += "" if setmode else _subnav(here, view.admin)
    nav += HIDE_TOKEN_BOX
    if request is not None:
        nav += PAGE_SNIPPET if page_without_token(request) else _stranger(_path(request))
    if request is not None and request.query_params.get("embed") == "1":
        nav = EMBED
    page = page.replace("</head>", HEAD + on_script(view.admin) + "</head>", 1).replace("<body>", f'<body class="app{" setmode" if setmode else ""}">', 1)
    page = page.replace(
        'content="width=device-width, initial-scale=1"',
        'content="width=device-width, initial-scale=1, viewport-fit=cover"',
    )
    page = page.replace(
        'content="width=device-width,initial-scale=1"',
        'content="width=device-width, initial-scale=1, viewport-fit=cover"',
    )
    if themes.SERVER != {"theme": themes.DEFAULT, "mode": "auto"}:
        page = page.replace(
            themes.HEAD_SCRIPT, themes.head_script(themes.SERVER["theme"], themes.SERVER["mode"]), 1
        )
    if "data-setup" in page:
        page = page.replace("</body>", SETUP_JS + "</body>", 1)
    return page.replace("/*BASE_CSS*/", BASE_CSS).replace("<!--NAV-->", nav)
