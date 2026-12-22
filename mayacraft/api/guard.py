"""Request guard: refuses requests that another website makes a home browser send."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_READ_ONLY = {"GET", "HEAD", "OPTIONS"}
_HOME_SUFFIXES = (".local", ".lan", ".home", ".internal", ".home.arpa")


class RequestGuard:
    """ASGI middleware: 403 for a public host name or a change sent from another site.

    The host check stops DNS rebinding, where a public name is pointed at a home address.
    `allowed_hosts` is a comma-separated list of extra names, e.g. `"craft.example.com"`.
    """

    def __init__(self, app: ASGIApp, allowed_hosts: str = "") -> None:
        self.app = app
        self.allowed = {name.strip().lower() for name in allowed_hosts.split(",") if name.strip()}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass allowed requests through unchanged, including event streams."""
        problem = self._problem(scope) if scope["type"] == "http" else None
        if problem is None:
            await self.app(scope, receive, send)
        else:
            await JSONResponse({"error": problem}, status_code=403)(scope, receive, send)

    def _problem(self, scope: Scope) -> str | None:
        headers = Headers(scope=scope)
        host = headers.get("host", "").lower()
        if not self._is_home(_hostname(host)):
            return "Unknown host name. Use the server's IP address or set [app] allowed_hosts."
        origin = headers.get("origin")
        if scope["method"] in _READ_ONLY or origin is None:  # curl and scripts send no Origin
            return None
        if _netloc(origin.lower()) != host:
            return "This request came from another website."
        return None

    def _is_home(self, name: str) -> bool:
        if not name:
            return False
        if name in self.allowed or "." not in name or name.endswith(_HOME_SUFFIXES):
            return True
        return _is_ip(name)


def _is_ip(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _hostname(host: str) -> str:
    """The name in a Host header without its port; "" if malformed."""
    try:
        return urlsplit(f"//{host}").hostname or ""
    except ValueError:
        return ""


def _netloc(origin: str) -> str:
    """The host and port in an Origin header; "" for `null` or a malformed value."""
    try:
        return urlsplit(origin).netloc
    except ValueError:
        return ""
