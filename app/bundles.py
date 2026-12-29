"""The setup wizard's choices: the module groups (app/modules/model.py GROUPS) as a few bundles to tick, instead of a box for
each module. A bundle is only a shortcut for switching its modules on or off together; the choice is still kept per module,
and the Modules page, which has the same groups, changes them one by one.
"""

from __future__ import annotations

from typing import Any

from app.modules.model import GROUPS, Module


def view(modules: list[Module]) -> list[dict[str, Any]]:
    """The groups that have a module in this list (what this install can switch on), in their order."""
    out = []
    for gid, (name, about) in GROUPS.items():
        mods = [m.id for m in modules if m.category == gid and not m.core]
        if mods:
            out.append({"id": gid, "name": name, "about": about, "modules": mods})
    return out
