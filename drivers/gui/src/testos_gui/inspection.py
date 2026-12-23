"""Bounded passive observation for explicitly trusted local development sites."""

import asyncio
from collections import Counter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .tour import Probe
from urllib.parse import urlsplit

SAMPLE = "http://127.0.0.1/__testos_sample__"
SAMPLE_HTML = """<!doctype html><meta charset=utf-8><title>UI sample</title>
<h1>Orders</h1><div style="width:200vw">Wide content</div>
<button>Details</button><input type="search"><img src="/missing.png">
<script>console.error('sample');throw new Error('sample')</script>"""

# Never return DOM text, attribute values, URLs, input values or arbitrary object keys.
MEASURE = """() => {
 const root = document.documentElement;
 const controls = document.querySelectorAll(
    'a[href],button,input:not([type=hidden]),textarea,select,[role=button],[role=link]');
 const images = document.images;
 let shown = 0, covered = 0, broken = 0;
 for (let i=0; i<Math.min(500, controls.length); i++) {
   const el = controls[i], r = el.getBoundingClientRect();
   const x = r.left + r.width/2, y = r.top + r.height/2;
   if (!r.width || !r.height || getComputedStyle(el).visibility !== 'visible'
      || x<0 || y<0 || x>=innerWidth || y>=innerHeight) continue;
   shown++;
   const hit = document.elementFromPoint(x,y);
   if (hit && !el.contains(hit)) covered++;
 }
 for (let i=0; i<Math.min(500, images.length); i++) {
   const img=images[i];
   if (img.currentSrc && img.complete && !img.naturalWidth) broken++;
 }
 return [root.clientWidth, root.clientHeight, Math.max(0,root.scrollWidth-root.clientWidth),
         controls.length,shown,covered,images.length,broken];
}"""
FIELDS = (
    "width",
    "height",
    "overflow_px",
    "controls",
    "in_view",
    "covered_centers",
    "images",
    "broken_images",
)
REQUEST_LIMIT = 80


def local_origin(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.port == 0
        or "\\" in url
        or any(ord(c) <= 32 for c in url)
    ):
        raise ValueError("Use http://127.0.0.1[:port]/path without credentials, query or fragment")
    return "http://127.0.0.1" + (f":{parsed.port}" if parsed.port not in (None, 80) else "")


async def observe(
    page: Any, url: str, *, sample: bool, probe: "Probe | None" = None
) -> dict[str, Any]:
    origin = local_origin(url)
    url = origin + (urlsplit(url).path or "/")
    if probe and probe.view_suffix:
        # Only the first reviewed document gets the exact, separately pinned parameter.
        url += probe.view_suffix
    counts: Counter[str] = Counter()
    # Only fixed categories, never the blocked URL, headers or query.
    blocked_resources: dict[str, Counter[str]] = {}
    events: list[dict[str, Any]] = []
    pending = 0
    requests = 0
    navigation = "not_started"

    def record(kind: str, status: int | None = None) -> None:
        counts[kind] += 1
        if len(events) < 100:
            events.append({"kind": kind, "status": status})

    def console(message: Any) -> None:
        if message.type == "error":
            record("console_error")

    async def socket(route: Any) -> None:
        if probe and probe.interacting:
            probe.interrupted=True
        record("blocked_socket")
        await route.close()

    async def handle(route: Any) -> None:
        nonlocal pending, requests
        requests += 1
        req = route.request
        if requests > REQUEST_LIMIT:
            record("over_budget")
            await route.abort()
            return
        reason = None
        if req.method != "GET":
            reason = "blocked_method"
        elif not req.url.startswith(origin + "/"):
            reason = "blocked_origin"
        elif probe and getattr(probe, "armed", False) and probe.plan.landing:
            if req.is_navigation_request():
                # A new window can start a request before its frame is available.
                try:
                    main_document = req.frame == page.main_frame
                except Exception:
                    main_document = False
                if (probe.landed or req.resource_type != "document"
                        or req.url != origin + probe.plan.landing.path
                        or not main_document):
                    reason = "blocked_navigation"
                else:
                    probe.landed = True
            elif not probe.landed or not probe.allowed(req.url, False, req.resource_type):
                reason = "blocked_interaction"
        elif req.is_navigation_request() and requests != 1:
            reason = "blocked_navigation"
        elif probe and probe.interacting:
            reason = "blocked_interaction"
        elif probe and not probe.allowed(req.url, requests == 1, req.resource_type):
            reason = "blocked_path"
        if reason:
            if probe and probe.interacting:
                probe.interrupted = True
            kind = req.resource_type
            if kind not in ("script", "stylesheet", "image", "document", "font", "fetch", "xhr"):
                kind = "other"
            blocked_resources.setdefault(reason, Counter())[kind] += 1
            record(reason)
            await route.abort()
            return
        pending += 1
        try:
            if probe and probe.session:
                try:
                    await probe.session.serve(route, requests==1)
                except Exception:
                    probe.session.stop("session_transport_failure")
                    raise
                return
            if probe and probe.mock is not None:
                body = probe.mock.get(urlsplit(req.url).path)
                await route.fulfill(
                    content_type={
                        "js": "application/javascript; charset=utf-8",
                        "css": "text/css; charset=utf-8",
                    }.get(req.url.rsplit(".", 1)[-1], "text/html; charset=utf-8"),
                    body=body or "",
                    status=200 if body else 404,
                )
                return
            if sample:
                if req.url == SAMPLE:
                    await route.fulfill(content_type="text/html", body=SAMPLE_HTML)
                else:
                    await route.fulfill(status=404, body="")
                return
            # Browser-managed redirects can bypass route callbacks. Never follow them.
            response = await route.fetch(max_redirects=0, timeout=5000)
            try:
                pin = (
                    probe.resource(req.url, req.resource_type)
                    if probe and hasattr(probe, "resource") else None
                )
                if (probe and getattr(probe, "armed", False) and req.is_navigation_request()
                    and (response.status != 200 or "content-disposition" in response.headers
                    or response.headers.get("content-type","").split(";")[0].strip().lower()
                    != "text/html")):
                    record("blocked_landing",response.status)
                    await route.abort()
                elif pin and (response.status != 200 or not pin.accepts(
                    response.headers.get("content-type", ""), await response.body()
                )):
                    record("blocked_resource_changed")
                    await route.abort()
                elif 300 <= response.status < 400:
                    record("blocked_redirect", response.status)
                    await route.abort()
                else:
                    await route.fulfill(response=response)
            finally:
                await response.dispose()
        except Exception:
            record("transport_error")
            try:
                await route.abort()
            except Exception:
                pass
        finally:
            pending -= 1

    def response_seen(response: Any) -> None:
        if response.status >= 400:
            record("http_error", response.status)

    page.on("pageerror", lambda _: record("page_error"))
    page.on("console", console)
    page.on("response", response_seen)
    await page.context.route("**/*", handle)
    await page.context.route_web_socket("**/*", socket)
    metrics: dict[str, int] = {}
    try:
        async with asyncio.timeout(12):
            response = await page.goto(url, wait_until="load", timeout=10000)
            navigation = "loaded" if response and response.ok else "http_error"
            await asyncio.sleep(0.3)
            values = await page.evaluate(MEASURE)
            if (
                not isinstance(values, list)
                or len(values) != len(FIELDS)
                or not all(type(v) is int and 0 <= v <= 2**31 - 1 for v in values)
            ):
                raise ValueError("invalid browser measurements")
            metrics = dict(zip(FIELDS, values, strict=True))
            if (probe and navigation == "loaded" and page.url == url
                and not (probe.session and probe.session.failure)):
                if probe.session and (pending or counts["over_budget"] or
                    any(code.startswith("blocked_") for code in counts)):
                    probe.session.stop("session_resource_incomplete")
                else:
                    if getattr(getattr(probe, "plan", None), "guard", None) and (
                        pending or any(v for k, v in counts.items() if k != "console_error")
                    ):
                        probe.gaps.append("control_changed")
                    else:
                        await probe.collect(page)
    except Exception:
        navigation = "incomplete"
    gaps = [name for name in counts if name.startswith("blocked_") or name == "over_budget"]
    if probe and getattr(probe, "landed", False) and probe.plan.landing:
        url = origin + probe.plan.landing.path
        if counts["http_error"] or counts["transport_error"] or counts["page_error"]:
            gaps.append("landing_error")
    if navigation != "loaded" or not metrics or page.url != url:
        gaps.append("navigation_or_snapshot")
    if pending:
        gaps.append("pending_requests")
    if metrics.get("controls", 0) > 500 or metrics.get("images", 0) > 500:
        gaps.append("element_limit")
    if sum(counts.values()) > len(events):
        gaps.append("event_limit")
    return {
        "schema": 1,
        "scope": "sample" if sample else "loopback",
        "navigation": navigation,
        "requests": requests,
        "metrics": metrics,
        "counts": dict(counts),
        "blocked_resources": {reason: dict(types) for reason, types in blocked_resources.items()},
        "events": events,
        "gaps": gaps,
        "actions_executed": 0,
        "assertions_verified": 0,
    }
