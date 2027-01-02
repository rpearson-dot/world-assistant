"""Finish setup at the command line, with the same checklist the Setup page shows (GET /v1/setup).

    docker compose exec -it api python -m app.setup_cli

Prints the core components, then for each module that needs a key asks for it (typed without echo; Enter skips, q stops)
and saves it as the page does (PUT /v1/settings/keys/<name>). Anything else (a place, a module's own page) is named with
where to go in the browser. It talks to the running app on this container's own port with the API token, so nothing it
does differs from the web page, and no key is ever printed.
"""

from __future__ import annotations

import getpass
import sys
from typing import Any

import httpx

from app.config import get_settings

BASE = "http://127.0.0.1:8000"
MARK = {"ready": "✓", "limited": "✓", "waiting": "…", "off": "-", "missing": "✗", "failing": "✗"}


def lines(setup: dict[str, Any]) -> list[str]:
    """The core components as one line each: mark, name, what is wrong if anything. Pure."""
    out = []
    for x in setup.get("you", []):
        note = f" ({x['note']})" if x.get("note") and x.get("state") not in ("ready", "limited") else ""
        out.append(f"  {MARK.get(x.get('state'), '?')} {x['name']}{note}")
    return out


def todo(setup: dict[str, Any]) -> list[dict[str, Any]]:
    """The modules that are on, need a key and do not have it: what this walk asks about, in the page's order. Pure."""
    rows = [x for x in [*setup.get("keys", []), *setup.get("free", [])] if x.get("enabled", True) and x.get("missing_keys")]
    return sorted(rows, key=lambda x: (x.get("category") or "", x["name"]))


def asking(name: str) -> tuple[str, bool]:
    """(what to ask for, in words, and whether to hide what is typed). An address is shown as it is typed. Pure."""
    from app.secretstore import KNOWN

    said = next((k.used_for for k in KNOWN if k.name == name), "") or name
    return said, not name.endswith("_url")


def questions(house: dict[str, Any]) -> list[dict[str, Any]]:
    """The house settings nobody has answered yet, which this walk asks once. Pure."""
    return [s for s in house.get("settings", []) if not s.get("answered")]


def ask_house(c: Any) -> None:
    """Ask the unanswered house settings (all-electric, currency, ...). Enter keeps the default; nothing is asked without a terminal."""
    if not sys.stdin.isatty():
        return
    try:
        rows = questions(c.get("/v1/house").raise_for_status().json())
    except httpx.HTTPError:
        return
    if not rows:
        return
    print("\nAbout the house (Enter keeps what is shown):")
    for s in rows:
        shown = ("yes" if s["value"] else "no") if s["kind"] == "bool" else str(s["value"])
        extra = f" [{'/'.join(s['choices'])}]" if s["choices"] else ""
        a = input(f"  {s['label']}{extra} ({shown}): ").strip()
        value: Any = s["value"] if not a else (a.lower() in ("y", "yes", "true", "1") if s["kind"] == "bool" else a)
        r = c.put(f"/v1/house/{s['key']}", json={"value": value})
        if not r.is_success:
            print(f"    not saved: {r.text[:120]}")


def main(argv: list[str] | None = None) -> int:
    token = get_settings().api_token
    c = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {token}"}, timeout=10)
    try:
        setup = c.get("/v1/setup").raise_for_status().json()
    except httpx.HTTPError as exc:
        print(f"Could not reach World Assistant on this container ({exc}). Is the stack running?")
        return 1
    print("The core:")
    print("\n".join(lines(setup)))
    if setup.get("required_missing"):
        print("\nStill to do before this install works: " + ", ".join(setup["required_missing"]) + ". Finish them in the web page (Setup).")
        return 0
    ask_house(c)
    rows = todo(setup)
    if not rows:
        print("\nEverything switched on has what it needs. Switch modules on or off under Modules in the web page.")
        return 0
    if not sys.stdin.isatty():
        print(f"\n{len(rows)} modules need a key. Run this with -it to enter them here, or use the Modules page.")
        return 0
    print("\nThe core is ready. What is left is optional: each module below adds a data source.")
    if input(f"Go through the {len(rows)} that need a key now? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Fine. Add them any time under Modules in the web page.")
        return 0
    print("Enter to skip one, q to stop.")
    for x in rows:
        print(f"\n{x['name']}: {x.get('unlocks', '')}")
        if x.get("link"):
            print(f"  Get a key: {x['link']}")
        for name in x["missing_keys"]:
            what, hide = asking(name)
            v = (getpass.getpass(f"  {what} (not shown as you type): ") if hide else input(f"  {what}: ")).strip()
            if v.lower() == "q":
                return 0
            if not v:
                continue
            r = c.put(f"/v1/settings/keys/{name}", json={"value": v})
            print("    saved." if r.is_success else f"  not saved: {r.text[:120]}")
    print("\nDone. The rest (places, switching modules on and off) is on the web pages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
