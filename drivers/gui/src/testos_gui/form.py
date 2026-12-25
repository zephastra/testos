"""Offline browser for native forms or one reviewed client bundle."""

import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl

from testos_contracts.form import MAX_RECORDS, FormPlan, RecordExpectations

ORIGIN = "http://testos.invalid"
CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'"


CLIENT_URL = "/_testos/client.js"
CAPTURE_MS = 300
CLIENT_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; "
    "connect-src 'self'; form-action 'none'; base-uri 'none'; worker-src 'none'"
)


class FormBrowser:
    """Record decoded form data in memory and verify it before dispatch to a trusted fixture."""

    def __init__(self, browser: Any, plan: FormPlan, client: bytes | None = None):
        self.browser = browser
        self.plan = plan
        self.client = client
        self.attempts = 0
        self.capturing = False
        self.payload: bytes | None = None
        self.used = False
        self.unexpected = False

    def read(
        self, html: str | Callable[[], str], *, entry: str | None = None, result: bool = False
    ) -> int:
        plan = self.plan
        journey = plan.journey
        if bool(journey) != (entry is not None) or result and (not journey or self.client):
            raise ValueError("Journey entry required")
        path = journey.result if journey and result else plan.page
        output = journey.output_id if journey and result else plan.output_id
        arrived = False
        permitted = not journey
        self.followed = False
        self.context = self.browser.new_context(
            java_script_enabled=self.client is not None,
            service_workers="block",
            accept_downloads=False,
            offline=True,
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(2500)
        loaded = False
        supplied = False

        def unexpected(*_: Any) -> None:
            self.unexpected = True

        if self.client is not None:
            self.page.on("pageerror", unexpected)
            self.context.on("page", unexpected)
            self.page.on("download", unexpected)
            self.page.on("websocket", unexpected)

        def handle(route: Any) -> None:
            nonlocal loaded, supplied, arrived
            request = route.request
            if (
                journey
                and not arrived
                and request.method == "GET"
                and request.url == ORIGIN + journey.entry
                and request.is_navigation_request()
                and request.frame == self.page.main_frame
            ):
                arrived = True
                route.fulfill(
                    status=200,
                    body=entry,
                    content_type="text/html; charset=utf-8",
                    headers={"Content-Security-Policy": CSP},
                )
                return
            if (
                permitted
                and not loaded
                and not self.unexpected
                and request.method == "GET"
                and request.url == ORIGIN + path
                and request.is_navigation_request()
                and request.frame == self.page.main_frame
            ):
                loaded = True
                try:
                    content = html() if callable(html) else html
                except Exception:
                    self.unexpected = True
                    route.abort()
                    return
                route.fulfill(
                    status=200,
                    body=content,
                    content_type="text/html; charset=utf-8",
                    headers={
                        "Content-Security-Policy": CLIENT_CSP if self.client is not None else CSP
                    },
                )
                return
            if self.client is not None and loaded and request.frame == self.page.main_frame:
                if (
                    not supplied
                    and request.method == "GET"
                    and request.url == ORIGIN + CLIENT_URL
                    and request.resource_type == "script"
                ):
                    supplied = True
                    route.fulfill(
                        status=200, body=self.client, content_type="application/javascript"
                    )
                    return
                if (
                    supplied
                    and self.capturing
                    and request.method == "POST"
                    and request.url == ORIGIN + plan.submit
                    and request.resource_type in ("fetch", "xhr")
                ):
                    self.attempts += 1
                    data = request.post_data_buffer or b""
                    content = request.headers.get("content-type", "").lower().replace(" ", "")
                    if (
                        0 < len(data) <= 2048
                        and content in ("application/json", "application/json;charset=utf-8")
                        and not {"cookie", "authorization"}.intersection(request.all_headers())
                    ):
                        # Hold until context close. No synthetic success or retry is shown to JS.
                        self.payload = data
                        return
            self.unexpected = True
            route.abort()

        self.context.route("**/*", handle)
        if journey:
            self.page.goto(ORIGIN + journey.entry, wait_until="load")
            link_id = journey.result_link if result else journey.form_link
            link = self.page.locator(f'[data-testid="{link_id}"]')
            if (
                not arrived
                or self.unexpected
                or self.page.url != ORIGIN + journey.entry
                or self.page.locator("base,iframe,frame,meta[http-equiv=refresh i]").count()
                or link.count() != 1
                or not link.is_visible()
                or not link.locator("xpath=self::a").count()
                or link.get_attribute("href") != path
                or any(link.get_attribute(k) is not None for k in ("target", "download", "ping"))
            ):
                raise ValueError("Missing or unexpected entry link")
            permitted = True
            link.click()
            self.page.wait_for_url(ORIGIN + path, wait_until="load")
            self.followed = loaded and not self.unexpected
        else:
            self.page.goto(ORIGIN + path, wait_until="load")
        field = self.page.locator(f'[data-testid="{output}"]')
        if self.client is not None:
            if not supplied:
                raise ValueError("Missing approved script")
            field.wait_for(state="visible")
        if (
            not loaded
            or self.unexpected
            or self.page.url != ORIGIN + path
            or field.count() != 1
            or not field.is_visible()
        ):
            raise ValueError("Missing rendered observation")
        value = field.inner_text().strip()
        if not re.fullmatch(r"-?(0|[1-9][0-9]{0,14})", value):
            raise ValueError("Expected a visible integer")
        return int(value)

    def _capture_json(self, button: Any) -> bytes:
        if self.unexpected:
            raise ValueError("Unexpected activity before submit")
        self.capturing = True
        button.click(timeout=2500)
        end = time.monotonic() + 2.5
        while not self.attempts and not self.unexpected and time.monotonic() < end:
            self.page.wait_for_timeout(25)
        if self.attempts:
            # Only observe attempts during this explicit window. No replay or outbound traffic.
            self.page.wait_for_timeout(CAPTURE_MS)
        if self.page.url != ORIGIN + self.plan.page:
            self.unexpected = True
        self.context.close()
        if self.unexpected or self.attempts != 1 or self.payload is None:
            raise ValueError("Expected one scoped JSON request")
        return self.payload

    def submit(self, send: Callable[[bytes], int]) -> int:
        plan = self.plan
        if self.used or self.unexpected:
            raise ValueError("Single submission only")
        self.used = True
        form = self.page.locator(f'form[id="{plan.form_id}"]')
        method = form.get_attribute("method") if form.count() == 1 else None
        target = form.get_attribute("action") if form.count() == 1 else None
        if (
            form.count() != 1
            or not form.is_visible()
            or (self.client is None and (method is None or target is None))
            or (method is not None and method.lower() != "post")
            or (target is not None and target != plan.submit)
            or form.get_attribute("target")
            or form.get_attribute("novalidate") is not None
            or form.get_attribute("enctype") not in (None, "application/x-www-form-urlencoded")
            or form.locator("input,select,textarea,button").count() != len(plan.fields) + 1
            or self.page.locator("[form],iframe,frame,meta[http-equiv=refresh i]").count()
        ):
            raise ValueError("Form outside scope")
        button = form.locator('button[type="submit"],input[type="submit"]')
        if (
            button.count() != 1
            or not button.is_visible()
            or any(
                button.get_attribute(k) is not None
                for k in (
                    "name",
                    "formaction",
                    "formmethod",
                    "formenctype",
                    "formtarget",
                    "formnovalidate",
                )
            )
        ):
            raise ValueError("Expected one approved submit control")
        fields = plan.synthetic()
        for name, value in fields.items():
            field = form.locator(f'[name="{name}"]')
            if field.count() != 1 or not field.is_visible() or not field.is_enabled():
                raise ValueError("Field missing")
            if field.locator("xpath=self::select").count():
                if field.get_attribute("multiple") is not None:
                    raise ValueError("Unsupported select")
                field.select_option(value=value)
            elif (
                field.locator("xpath=self::input | self::textarea").count()
                and (field.get_attribute("type") or "text").lower() in ("number", "text", "email")
                and field.is_editable()
            ):
                field.fill(value)
            else:
                raise ValueError("Unsupported control")
            if field.input_value() != value:
                raise ValueError("Input could not be verified")

        if self.client is not None:
            return send(self._capture_json(button))
        if not button.is_enabled():
            raise ValueError("Submit control disabled")
        captured: list[bytes] = []

        def capture(route: Any) -> None:
            req = route.request
            payload = req.post_data_buffer or b""
            if (
                not captured
                and req.method == "POST"
                and req.url == ORIGIN + plan.submit
                and req.frame == self.page.main_frame
                and req.is_navigation_request()
                and req.headers.get("content-type") == "application/x-www-form-urlencoded"
                and 0 < len(payload) <= 2048
            ):
                captured.append(payload)
                # Keep the browser offline. Never follow a redirect.
                route.fulfill(status=200, body="", content_type="text/plain")
            else:
                self.unexpected = True
                route.abort()

        self.context.route("**/*", capture)
        with self.page.expect_request(lambda r: r.method == "POST", timeout=3500):
            button.click()
        if (
            self.unexpected
            or len(captured) != 1
            or sorted(
                parse_qsl(
                    captured[0].decode("ascii"),
                    keep_blank_values=True,
                    strict_parsing=True,
                    errors="strict",
                    max_num_fields=8,
                )
            )
            != sorted(fields.items())
        ):
            raise ValueError("Browser submitted unexpected data")
        return send(captured[0])


def read_pairs(page: Any, rule: RecordExpectations) -> list[tuple[int, int]]:
    """Read only the two approved columns, keeping integer text exact across JS."""
    data = page.evaluate(
        """({id, key, value, limit}) => {
          const nodes = document.querySelectorAll('#' + id);
          const t = nodes[0];
          const visible = e => e && !e.closest('[hidden],[aria-hidden=true],[data-private]') &&
            e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}) &&
            e.offsetHeight > 0 && e.offsetWidth > 0;
          if (nodes.length !== 1 || !(t instanceof HTMLTableElement) || !visible(t) ||
              t.tBodies.length !== 1 || t.tBodies[0].rows.length > limit ||
              t.querySelector('table, [rowspan], [colspan]') || t.tFoot) return null;
          const cell = c => {
            if (!visible(c) || c.tagName !== 'TD' || c.childElementCount) return null;
            return c.innerText.trim();
          };
          return Array.from(t.tBodies[0].rows, r => [cell(r.cells[key]),cell(r.cells[value])]);
        }""",
        dict(id=rule.result_table, key=rule.key_index, value=rule.value_index, limit=MAX_RECORDS),
    )
    if not isinstance(data, list) or any(
        not isinstance(s, str) or not re.fullmatch(r"-?(0|[1-9][0-9]{0,18})", s)
        for pair in data
        for s in pair
    ):
        raise ValueError("Missing or ambiguous visible record table")
    return [(int(k), int(v)) for k, v in data]
