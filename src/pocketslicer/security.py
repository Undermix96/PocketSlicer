"""HTTP-level protections (D52, D55): request origin, host, transport and response headers.

Pure functions of the request headers, so they are tested without a server.
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SESSION_COOKIE = "pocketslicer_session"

# D55. Do not break: no inline scripts or styles may be added to the web app; styles set from
# code go through the CSSOM (element.style), which this policy allows.
CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "base-uri 'none'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "img-src 'self' data: blob:",
        "worker-src 'self' blob:",
    )
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
}


def _first(value: str | None) -> str:
    """The first entry of a header a chain of proxies may have extended."""
    return (value or "").split(",")[0].strip()


def request_host(headers: Mapping[str, str]) -> str:
    """The host the browser addressed: the proxy's forwarded host first, then Host."""
    return (_first(headers.get("x-forwarded-host")) or headers.get("host", "")).lower()


def is_cross_origin(headers: Mapping[str, str]) -> bool:
    """True when a browser sent this request from another site or origin (D55).

    Fetch Metadata first; browsers before 2023 send none, then Origin is compared with the host.
    A request with neither header is not from a cross-origin page (scripts still need a session).
    """
    site = headers.get("sec-fetch-site")
    if site is not None:
        return site not in ("same-origin", "none")
    origin = headers.get("origin")
    if origin is None:
        return False
    if origin == "null":
        return True
    return urlsplit(origin).netloc.lower() != request_host(headers)


def host_allowed(headers: Mapping[str, str], allowed: tuple[str, ...]) -> bool:
    """With ALLOWED_HOSTS set, the Host header must name one of them (with or without port)."""
    if not allowed:
        return True
    host = headers.get("host", "").lower()
    if host in allowed:
        return True
    # Without the port; an IPv6 literal keeps its brackets: [::1]:8080 -> [::1].
    name = host.split("]")[0] + "]" if host.startswith("[") else host.rsplit(":", 1)[0]
    return name in allowed


def came_over_https(scheme: str, headers: Mapping[str, str]) -> bool:
    """HTTPS to the app or to the reverse proxy in front of it (research 2026-12-02 §5).

    A forged X-Forwarded-Proto only makes the browser drop the Secure cookie over HTTP.
    """
    return scheme == "https" or _first(headers.get("x-forwarded-proto")).lower() == "https"
