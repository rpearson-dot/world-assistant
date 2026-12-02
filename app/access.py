"""Who may view and who may change each thing a module offers (module SDK 8). Declared now, enforced when people and elevated rights
are built (the user-accounts design): nothing is refused because of these yet.

Every tool, page, key, house setting and thing a module does on its own has two levels:
  view   - everyone, user (a signed-in person), admin, or never (a secret: only "set" or "not set" is ever shown);
  change - act, configure, house_critical, secrets or people (the action classes), the last three needing an admin who holds
           elevated rights.
A module declares only what differs from the default (everyone may view, `configure` to change): Module.access, keyed
"tool:name", "page:/path", "key:name", "setting:name" or "act:name". A key is never shown whatever is declared. Anything a
module does on its own (Module.acts) changes only with `house_critical`.
"""

from __future__ import annotations

from typing import Any

from app.modules.model import Module

VIEW = ("everyone", "user", "admin", "never")
CHANGE = ("act", "configure", "house_critical", "secrets", "people")
DEFAULT = ("everyone", "configure")
KINDS = ("tool", "page", "key", "setting", "act")


def level(m: Module, kind: str, name: str) -> dict[str, Any]:
    """The view and change level of one thing of a module, and whether the module said so (declared) or it is the default."""
    got = m.access.get(f"{kind}:{name}")
    if kind == "key":
        return {"view": "never", "change": (got or ("never", "secrets"))[1], "declared": True}
    if kind == "act":
        return {"view": (got or DEFAULT)[0], "change": "house_critical", "declared": True}
    if got:
        return {"view": got[0], "change": got[1], "declared": True}
    return {"view": DEFAULT[0], "change": DEFAULT[1], "declared": False}


def items(m: Module) -> list[dict[str, Any]]:
    """Everything of a module that has a level: its tools, pages, keys, house settings and what it does on its own."""
    out = [("tool", t) for t in m.tools] + [("page", p) for _s, _i, p, _l in m.tabs] + [("key", k) for k in m.keys]
    out += [("setting", h) for h in m.house] + [("act", a[0]) for a in m.acts]
    return [{"module": m.id, "kind": k, "name": n, **level(m, k, n)} for k, n in out]


def problems(m: Module) -> list[str]:
    """What is wrong with a module's declared levels (an unknown level, or a name that is not one of its things)."""
    real = {f"{k}:{n}" for k, n in [("tool", t) for t in m.tools] + [("page", p) for _s, _i, p, _l in m.tabs]
            + [("key", k) for k in (*m.keys, *m.more_keys)] + [("setting", h) for h in m.house] + [("act", a[0]) for a in m.acts]}  # fmt: skip
    out = []
    for key, got in m.access.items():
        if key.split(":", 1)[0] not in KINDS or key not in real:
            out.append(f"{key} is not one of the module's things")
        if not isinstance(got, tuple) or len(got) != 2 or got[0] not in VIEW or got[1] not in CHANGE:
            out.append(f"{key}: levels must be (view, change) from {VIEW} and {CHANGE}")
    for a in m.acts:
        if len(a) != 3 or a[2] not in ("shadow", "off"):
            out.append(f"act {a[0] if a else '?'}: needs (what, where it is switched, 'shadow' or 'off')")
    return out
