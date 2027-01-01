"""Single-origin transport and public HTTPS authorization. No direct browser fallback."""

import asyncio
import base64
import http.client
import ipaddress
import json
import re
import socket
import ssl
from collections import Counter
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from testos_contracts.web_check import WebPlan, path_ok, site_host

Row = dict[str, Any]
MAX_RESPONSE = 8 * 1024 * 1024
STATIC = {
    "Stylesheet": ("css",),
    "Script": ("js", "mjs"),
    "Font": ("woff", "woff2", "ttf"),
    "Image": ("png", "webp", "jpg", "jpeg", "gif", "ico", "svg", "avif"),
}
SKIP_HEADERS = {
    "connection",
    "proxy-connection",
    "transfer-encoding",
    "content-length",
    "upgrade",
    "keep-alive",
    "proxy-authorization",
    "host",
    "accept-encoding",
    "alt-svc",
    "report-to",
    "nel",
    "reporting-endpoints",
    "refresh",
    "link",
}


def resolve(host: str) -> str:
    addresses = [
        ipaddress.ip_address(item[4][0])
        for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ]
    if not addresses or any(
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv6Address) and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))
        for ip in addresses
    ):
        raise ValueError("A public HTTPS address is required")
    return str(min(addresses, key=lambda ip: ip.version))


def tls_socket(host: str, ip: str) -> ssl.SSLSocket:
    # Pin the connection to the checked IP while retaining hostname and CA verification.
    with socket.create_connection((ip, 443), timeout=10) as raw:
        return ssl.create_default_context().wrap_socket(raw, server_hostname=host)


def send(
    host: str, ip: str, path: str, method: str, headers: Row, data: bytes
) -> tuple[int, list[Row], bytes]:
    conn = http.client.HTTPSConnection(host, timeout=10)
    try:
        conn.sock = tls_socket(host, ip)
        conn.auto_open = 0
        return exchange(conn, path, method, headers, data)
    finally:
        conn.close()


def exchange(
    conn: http.client.HTTPConnection, path: str, method: str, headers: Row, data: bytes
) -> tuple[int, list[Row], bytes]:
    clean = {
        key: value
        for key, value in headers.items()
        if key.lower() not in SKIP_HEADERS and not key.startswith(":")
    }
    clean["Accept-Encoding"] = "identity"
    conn.request(
        method, path, body=data if method in ("POST", "PUT", "PATCH") else None, headers=clean
    )
    response = conn.getresponse()
    if response.getheader("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("Unsupported encoding")
    body = response.read(MAX_RESPONSE + 1)
    if len(body) > MAX_RESPONSE:
        raise ValueError("Response too large")
    fields = [
        {"name": k, "value": v} for k, v in response.getheaders() if k.lower() not in SKIP_HEADERS
    ]
    return response.status, fields, body


def carries(data: bytes, media: str, key: str, marker: str) -> bool:
    """Require the exact run marker in both write requests. Reject duplicate keys."""

    def unique(pairs: list[tuple[str, Any]]) -> Row:
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate field")
        return dict(pairs)

    try:
        if media == "application/json":
            obj = json.loads(data, object_pairs_hook=unique)
            return isinstance(obj, dict) and obj == {key: marker}
        if media == "application/x-www-form-urlencoded":
            pairs = parse_qsl(data.decode(), keep_blank_values=True, strict_parsing=True)
            return unique(pairs) == {key: marker}
    except (ValueError, RecursionError):
        return False
    return False


class Transport:
    """Deny unintercepted traffic. Subclasses authorize and send one request at a time."""

    def __init__(self, origin: str, limit: int):
        self.origin = origin
        self.limit = limit
        self.pages: set[str] = set()
        self.requests = 0
        self.size = 0
        self.gaps: Counter[str] = Counter()
        self.errors: Counter[str] = Counter()
        self.hints: list[str] = []
        self.armed: tuple[str, str] | None = None
        self.sent: set[str] = set()
        self.statuses: dict[str, int] = {}
        self.pending = 0
        self.closed = False
        self.expired = False
        self.frame = ""
        self.lock = asyncio.Lock()

    def target(self, url: str) -> str:
        if not url.startswith(self.origin + "/"):
            return ""
        return url[len(self.origin) :]

    def suggest(self, kind: str, path: str) -> None:
        """For the operator's local scope review only. Never visit a suggestion."""
        hint = f"{kind} {path}"
        if (
            len(self.hints) < 100
            and len(path) <= 180
            and "?" not in path
            and path_ok(path, view=True)
            and hint not in self.hints
        ):
            self.hints.append(hint)

    def permit(self, request: Row, kind: str, payload: bytes) -> str:
        raise NotImplementedError

    def transmit(
        self, path: str, method: str, headers: Row, body: bytes
    ) -> tuple[int, list[Row], bytes]:
        raise NotImplementedError

    def received(self, purpose: str, status: int, data: bytes) -> None:
        """Optional in-memory response check, before releasing a response to the tab."""

    async def handle(self, cdp: Any, event: Row) -> None:
        rid = event["requestId"]
        self.pending += 1
        try:
            req = event["request"]
            kind = event["resourceType"]
            if event.get("frameId") != self.frame:
                self.gaps["frame_blocked"] += 1
                return
            if self.requests >= self.limit or self.size >= 64 * 1024 * 1024:
                self.gaps["budget"] += 1
                return
            body = req.get("postData", "").encode("utf-8")
            purpose = self.permit(req, kind, body)
            if not purpose:
                if req["method"] == "GET":
                    self.suggest("GET", self.target(req["url"]))
                self.gaps["outside_scope"] += 1
                return
            self.requests += 1
            async with self.lock:
                if self.closed or self.expired or self.size >= 64 * 1024 * 1024:
                    self.gaps["stopped"] += 1
                    return
                status, headers, data = await asyncio.to_thread(
                    self.transmit,
                    self.target(req["url"]),
                    req["method"],
                    req["headers"],
                    body,
                )
                self.size += len(data)
            if purpose in self.sent:
                self.statuses[purpose] = status
            self.received(purpose, status, data)
            if status >= 400:
                self.errors[f"http_{status}"] += 1
                if status in (401, 403):
                    self.expired = True
            if 300 <= status < 400:
                locations = [h["value"] for h in headers if h["name"].lower() == "location"]
                dest = locations[0] if len(locations) == 1 else ""
                dest = self.target(dest) if dest.startswith(("https://", "http://")) else dest
                if (
                    not path_ok(dest, view=True)
                    or dest.split("#")[0] not in self.pages
                    or (
                        req["method"] != "GET"
                        and (req["method"] != "POST" or status not in (302, 303))
                    )
                ):
                    self.gaps["redirect_blocked"] += 1
                    self.suggest("redirect", dest)
                    return
            await cdp.send(
                "Fetch.fulfillRequest",
                dict(
                    requestId=rid,
                    responseCode=status,
                    responseHeaders=headers,
                    body=base64.b64encode(data).decode("ascii"),
                ),
            )
            rid = ""
        except Exception:
            self.gaps["transport"] += 1
        finally:
            self.pending -= 1
            if rid:
                try:
                    await cdp.send(
                        "Fetch.failRequest", dict(requestId=rid, errorReason="BlockedByClient")
                    )
                except Exception:
                    self.gaps["cancelled"] += 1


class Boundary(Transport):
    def __init__(self, plan: WebPlan, ip: str):
        super().__init__(plan.origin, plan.requests)
        self.plan = plan
        self.host = site_host(plan.origin)
        self.ip = ip
        self.pages = {view.path.split("#")[0] for view in plan.views}
        if plan.login:
            self.pages.add(plan.login.page.split("#")[0])
        self.allowed = self.pages | set(plan.reads)
        self.detail_fetch: str | None = None
        self.page_read: Callable[[str], bool] | None = None

    def transmit(
        self, path: str, method: str, headers: Row, body: bytes
    ) -> tuple[int, list[Row], bytes]:
        return send(self.host, self.ip, path, method, headers, body)

    def arm(self, purpose: str, marker: str = "") -> None:
        if self.closed or self.armed or purpose in self.sent:
            raise ValueError("Effect already claimed")
        if purpose == "login" and self.plan.login and not self.sent:
            self.armed = (purpose, "")
        elif (
            self.plan.trial
            and re.fullmatch("TestOS[a-f0-9]{16}", marker)
            and (purpose == "create" or (purpose == "remove" and "create" in self.sent))
        ):
            self.armed = (purpose, marker)
        else:
            raise ValueError("Unapproved operation")

    def permit(self, request: Row, kind: str, payload: bytes) -> str:
        """Return a fixed purpose or refuse. Never log the supplied request."""
        path = self.target(request["url"])
        headers = {k.lower(): v for k, v in request.get("headers", {}).items()}
        if (
            self.closed
            or self.expired
            or not path_ok(path)
            or (headers.keys() & {"x-http-method", "x-http-method-override", "x-method-override"})
        ):
            return ""
        if request["method"] == "GET" and not payload:
            if kind == "Document":
                return "view" if path in self.pages else ""
            if kind in ("XHR", "Fetch") and path == self.detail_fetch:
                self.detail_fetch = None
                return "detail"
            if path in self.allowed:
                return "read"
            if kind in ("XHR", "Fetch") and self.page_read and self.page_read(path):
                return "page_read"
            asset = urlsplit(path).path
            if asset.endswith(tuple("." + ext for ext in STATIC.get(kind, ()))) and any(
                asset.startswith(prefix) for prefix in self.plan.static_dirs
            ):
                return "static"
        if request["method"] != "POST" or not self.armed or not 0 < len(payload) <= 65536:
            return ""
        media = headers.get("content-type", "").partition(";")[0].lower()
        if media not in ("application/json", "application/x-www-form-urlencoded"):
            return ""
        purpose, marker = self.armed
        if purpose == "login":
            if not self.plan.login or path != self.plan.login.post:
                return ""
        else:
            trial = self.plan.trial
            if not trial or path != (
                trial.create_post if purpose == "create" else trial.remove_post
            ):
                return ""
            if not carries(payload, media, trial.marker_key, marker):
                return ""
        self.sent.add(purpose)
        self.armed = None
        return purpose
