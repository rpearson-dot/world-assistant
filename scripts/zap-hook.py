"""A hook for OWASP ZAP's baseline scan (zap-baseline.py --hook): show ZAP every page before its passive rules run.

The baseline's own spider follows plain links from the start page, which on a site that draws its pages with JavaScript
finds very little: the scan then passes having looked at almost nothing. This hook opens the start page and each path
in ZAP_SEED_PATHS (comma separated), follows the same-site links in what comes back (one level), and has ZAP request
each one, so the passive rules (security headers, cookies, information leaks) see every page. It sends ZAP_SEED_TOKEN
as a bearer token when set, as a signed-in browser would. At the end it writes how many URLs ZAP saw to urls.txt, so
the CI step can fail a scan that reached too little.

Runs inside the ZAP container (Python 3 standard library only). Used by World Assistant, Tariff Compare and Revision
Assistant alike.
"""

import os
import re
import urllib.parse
import urllib.request

LINK = re.compile(r"""href=["'](/[^"'#?\s]*)""")


def _get(url: str) -> str:
    if not url.startswith(("http://", "https://")):
        return ""
    req = urllib.request.Request(url)  # nosec B310 - http(s) only, to the CI's own container
    token = os.environ.get("ZAP_SEED_TOKEN", "")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # nosec B310
            if "html" not in r.headers.get("content-type", ""):
                return ""
            return r.read(2_000_000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - a page that fails is still requested through ZAP below
        return ""


def zap_started(zap, target):
    base = target.rstrip("/")
    paths = ["/"] + [p.strip() for p in os.environ.get("ZAP_SEED_PATHS", "").split(",") if p.strip()]
    seen: list[str] = []
    for p in paths:
        for q in [p, *LINK.findall(_get(base + p))]:
            q = urllib.parse.urljoin("/", q)
            if q not in seen and not q.startswith(("/static/", "/icons/")) and len(seen) < 400:
                seen.append(q)
    for q in seen:
        try:
            zap.core.access_url(base + q, followredirects=True)
        except Exception:  # noqa: BLE001, S112 - one page that fails does not stop the rest
            continue
    print(f"zap-hook: asked ZAP for {len(seen)} pages: {' '.join(seen[:80])}")


def zap_pre_shutdown(zap):
    try:
        n = len(zap.core.urls())
    except Exception:  # noqa: BLE001
        n = 0
    with open("/zap/wrk/urls.txt", "w") as f:
        f.write(str(n))
