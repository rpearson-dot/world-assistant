"""Is this request from the local network? If so, the web pages and API need no token.

A token on every page is unfriendly on the home network, so a request counts as local, and is let in
without one, only when all of these hold (WA_LOCAL_NO_TOKEN=false turns it off entirely):

* it reached this server directly from a private, loopback, link-local or Tailscale (100.64.0.0/10)
  address. Anything that came through a reverse proxy (a Forwarded / X-Forwarded-* / X-Real-IP header) is
  never local, because the proxy could be relaying the internet;
* the Host it asked for is an IP address, ``localhost``, a single-label name (``nas``), a home-network name
  (``.local``, ``.lan``, ``.home``, ``.home.arpa``, ``.internal``, ``.localdomain``, ``.ts.net``) or one of
  WA_LOCAL_HOSTS. A web page on someone else's domain cannot then re-point its name at this server
  (DNS rebinding) and read it;
* a change (anything but GET, HEAD, OPTIONS) comes from this server's own pages: a browser's Origin, when
  sent, must be this host, and Sec-Fetch-Site must not say cross-site. Another site open in the same
  browser cannot submit to it.

Never expose the port to the internet: with port forwarding, Docker can present an outside connection as
coming from its own gateway, which is a private address.

In the full stack every request reaches the api through its front door, wa-proxy (deploy/proxy/Caddyfile), so the
api can be swapped without a gap. The proxy passes on who connected to it (X-WA-Peer) and the forwarding headers
the request came with (X-WA-Hops), and drops its own. Those two are believed only when the connection itself comes
from the proxy container (WA_FRONT_PROXY), so the rules above apply to the real client, as they would without it.
"""

from __future__ import annotations

import socket
import time
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection

from app.config import get_settings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
PROXY_HEADERS = (
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-real-ip",
)
HOME_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".ts.net")
TAILSCALE = ip_network("100.64.0.0/10")


def _ip(host: str | None) -> IPv4Address | IPv6Address | None:
    try:
        ip = ip_address(host or "")
    except ValueError:
        return None
    if isinstance(ip, IPv6Address) and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


def via_front(conn: HTTPConnection) -> bool:
    """The connection comes from the stack's own front door, so its X-WA-Peer and X-WA-Hops can be believed."""
    front = get_settings().front_proxy
    if not front or "x-wa-peer" not in conn.headers:
        return False
    ip = _ip(conn.client.host if conn.client else None)
    return ip is not None and str(ip) in _proxy_ips(front)


def _peer(conn: HTTPConnection) -> IPv4Address | IPv6Address | None:
    """Who connected: the client itself, or, through the front door, whoever connected to it."""
    if via_front(conn):
        return _ip(conn.headers.get("x-wa-peer"))
    return _ip(conn.client.host if conn.client else None)


def proxied(conn: HTTPConnection) -> bool:
    """Came through a reverse proxy other than the stack's own front door."""
    if via_front(conn):
        return bool(conn.headers.get("x-wa-hops", "").strip())
    return any(h in conn.headers for h in PROXY_HEADERS)


def private_peer(conn: HTTPConnection) -> bool:
    ip = _peer(conn)
    if ip is None:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or (isinstance(ip, IPv4Address) and ip in TAILSCALE)
    )


def host_name(raw: str) -> str:
    """The name part of a Host header: no port, no IPv6 brackets, lower case."""
    raw = raw.strip().lower()
    if raw.startswith("["):
        return raw[1 : raw.find("]")] if "]" in raw else raw[1:]
    return raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw


def home_host(raw: str, extra: str = "") -> bool:
    name = host_name(raw).rstrip(".")
    if not name:
        return False
    try:
        ip_address(name)
        return True
    except ValueError:
        pass
    allowed = {h.strip().lower() for h in extra.split(",") if h.strip()}
    return name == "localhost" or name in allowed or "." not in name or name.endswith(HOME_SUFFIXES)


def same_origin(conn: HTTPConnection, method: str) -> bool:
    if method.upper() in SAFE_METHODS:
        return True
    if conn.headers.get("sec-fetch-site", "").lower() in ("cross-site", "same-site"):
        return False
    origin = conn.headers.get("origin")
    if origin is None:
        return True  # not a browser (curl, a script, Home Assistant)
    return urlsplit(origin).netloc.lower() == conn.headers.get("host", "").strip().lower()


def is_local(conn: HTTPConnection, method: str = "GET") -> bool:
    s = get_settings()
    if not s.local_no_token:
        return False
    if proxied(conn):
        return False
    return (
        private_peer(conn)
        and home_host(conn.headers.get("host", ""), s.local_hosts)
        and same_origin(conn, method)
    )


# --- Tailscale (docker-compose.tailscale.yml) -----------------------------------------------------------
# The sidecar answers https://<name>.<tailnet>.ts.net and passes requests on to the api, adding the tailnet
# user's identity. Such a request is a proxied one, so is_local() says no; instead:
#   * pages from the tailnet hide the token box (a page holds no data);
#   * the API answers without a token only the browser's own same-origin fetches from those pages, so the
#     web interface works from your phone while Siri Shortcuts, MCP clients and scripts still need the token.

_proxy_cache: dict[str, tuple[float, frozenset[str]]] = {}


def _proxy_ips(name: str) -> frozenset[str]:
    """A container's addresses on the stack's network (the Tailscale sidecar, the front door), looked up at most
    once a minute."""
    hit = _proxy_cache.get(name)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    try:
        ips = frozenset(str(info[4][0]) for info in socket.getaddrinfo(name, None))
    except OSError:
        ips = frozenset()
    _proxy_cache[name] = (time.monotonic(), ips)
    return ips


def from_tailnet(conn: HTTPConnection) -> bool:
    """Came through this stack's Tailscale sidecar, from a signed-in tailnet user."""
    s = get_settings()
    if not (s.tailscale_proxy and s.tailnet_web_no_token):
        return False
    ip = _peer(conn)
    return (
        ip is not None
        and str(ip) in _proxy_ips(s.tailscale_proxy)
        and bool(conn.headers.get("tailscale-user-login"))
    )


def tailnet_page_fetch(conn: HTTPConnection, method: str = "GET") -> bool:
    """A fetch made by one of this server's pages, in a browser on the tailnet.

    Sec-Fetch-Site is set by the browser itself and a page cannot change it, so "same-origin" means the
    request came from this server's own page. Scripts and Shortcuts do not send it, so they need the token.
    (A tailnet device that sends the header by hand gets in; it is already on your tailnet.)
    """
    return from_tailnet(conn) and conn.headers.get("sec-fetch-site", "").lower() == "same-origin"


def page_without_token(conn: HTTPConnection) -> bool:
    """Serve a page with the token box hidden: on the home network, or in a browser on the tailnet."""
    return is_local(conn) or from_tailnet(conn)


# The pages were written with a box for the API token. Nobody is shown it any more: a page asks as whoever Tailscale says you
# are, or as the home network (which may only look; app/auth.py). The one place to type a token is /signin.
HIDE_TOKEN_BOX = (
    "<style>#t{display:none}#auth{display:none}"
    ".bar:has(>#t):not(:has(>:not(#t):not(#go):not(button.primary))){display:none}.bar:has(>#t)>#go{display:none}</style>"
)
# On a page served to a browser that needs no token: the pages send whatever is kept for them, so a placeholder is kept (only
# when there is no real token), and the API lets it through.
PAGE_SNIPPET = (
    "<script>try{if(!sessionStorage.getItem('wa_token'))sessionStorage.setItem('wa_token','local')}catch(e){}</script>"
)
