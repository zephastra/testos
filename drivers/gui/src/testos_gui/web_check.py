"""Observe reviewed browser actions. All site traffic passes through the scoped transport."""

import asyncio
import hashlib
import json
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from typing import Any

from testos_contracts.web_check import Interaction, Readback, WebPlan, site_host

from .inspection import FIELDS, MEASURE
from .web_boundary import Boundary, Transport, resolve

Row = dict[str, Any]
CONTROLS = (
    "a[href],input:not([type=hidden]),textarea,button,select,[role=button],[role=link],summary"
)
SCAN = """els => els.slice(0,300).map(el => {
    const kind = el.tagName.toLowerCase();
    const type = kind === 'input' ? el.type : kind;
    const available = !!el.getClientRects().length && !el.matches(':disabled') && !el.readOnly &&
                      !el.closest('[inert],[aria-disabled=true]') &&
                      getComputedStyle(el).visibility === 'visible';
    const pair = kind === 'select' && !el.multiple && el.options.length === 2 &&
        el.selectedIndex >= 0 && [...el.options].every(x => !x.matches(':disabled') && !x.hidden);
    const plain = ['text','search','textarea'].includes(type) && !el.value &&
        ['','on','off'].includes(el.autocomplete) &&
        !el.form?.querySelector('input[type=password]');
    const eligible = available && (plain || pair || (type === 'checkbox' && !el.indeterminate));
    const initial = pair ? [el.selectedIndex, ...[...el.options].map(o => o.value)] :
        (type === 'checkbox' ? el.checked : null);
    return [type, available, el.required === true, eligible, initial,
            kind === 'a' ? el.href : '', el.id, el.name || '', el.getAttribute('aria-label') || ''];
})"""
TYPES = {
    "text",
    "search",
    "textarea",
    "checkbox",
    "select",
    "a",
    "button",
    "summary",
    "number",
    "date",
    "time",
    "radio",
    "password",
    "email",
    "submit",
    "file",
    "tel",
}


class Missing(Exception):
    """Fixed internal categories only."""


async def discard(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    # Unintercepted browser connections (popups, worker targets, etc.) cannot go upstream.
    writer.close()


class Visit:
    def __init__(self, plan: WebPlan, boundary: Boundary, progress: Callable[[Row], None]):
        self.plan = plan
        self.net = boundary
        self.progress = progress
        self.page: Any = None
        self.path_ids = {v.path: i for i, v in enumerate(plan.views, 1)}
        self.report: Row = dict(
            pages=[],
            checks=[],
            interactions=[],
            login="NOT_RUN" if plan.login else "NONE",
            recovery="NOT_REQUIRED",
            trial="NOT_RUN",
            stop=None,
        )

    def checkpoint(self) -> None:
        self.report.update(
            requests=self.net.requests,
            gaps=dict(self.net.gaps),
            incidents=dict(self.net.errors),
            posts=dict(self.net.statuses),
        )
        self.progress(self.report)

    async def settle(self) -> None:
        await self.page.wait_for_timeout(self.plan.settle_ms)
        for _ in range(self.pending_ms // 100):
            if not self.net.pending or self.net.expired:
                break
            await self.page.wait_for_timeout(100)
        if self.net.expired:
            raise Missing("access_denied")
        if self.net.pending:
            raise Missing("pending_requests")
        if "budget" in self.net.gaps:
            raise Missing("budget")

    async def visible(self, selector: str) -> Any:
        field = self.page.locator("css=" + selector)
        await field.wait_for(state="visible")
        return field

    async def open(self, path: str) -> None:
        response = await self.page.goto(self.plan.origin + path, wait_until="domcontentloaded")
        if not response or not response.ok:
            raise Missing("document_failed")
        await self.settle()
        if self.net.target(self.page.url) != path:
            raise Missing("unexpected_location")

    async def page_at(self, i: int) -> None:
        view = self.plan.views[i - 1]
        await self.open(view.path)
        if self.plan.login:
            await self.visible(self.plan.login.ready)
        if view.ready:
            await self.visible(view.ready)
        if view.shape and (await self.scan())["shape"] != view.shape:
            raise Missing("page_changed")

    pending_ms = 10000
    login_wait_ms = 10000

    async def login(self, credentials: tuple[str, str] | None) -> None:
        login = self.plan.login
        if not login:
            return
        self.report["login"] = "UNCONFIRMED"
        await self.open(login.page)
        if await self.page.locator("css=" + login.ready).is_visible():
            raise Missing("login_marker_already_present")
        if self.net.gaps or self.net.errors:
            raise Missing("login_page_incomplete")
        if login.mode == "form":
            if not credentials or not all(credentials):
                raise Missing("credentials_missing")
            password = await self.visible(login.password_field or 'input[type="password"]:visible')
            if await password.get_attribute("type") != "password":
                raise Missing("password_field_required")
            user = await self.visible(
                login.user_field
                or (
                    'input[type="text"]:visible,input[type="email"]:visible,'
                    "input:not([type]):visible"
                )
            )
            submit = await self.visible(
                login.submit
                or (
                    'button[type="submit"]:visible,input[type="submit"]:visible,'
                    "form button:not([type]):visible"
                )
            )
            if self.net.target(self.page.url) != login.page:
                raise Missing("login_page_changed")
            await user.fill(credentials[0])
            await password.fill(credentials[1])
            if self.net.target(self.page.url) != login.page or self.net.gaps:
                raise Missing("login_page_changed")
            self.net.arm("login")
            await submit.click()
        else:
            self.net.arm("login")
        try:
            await self.page.locator("css=" + login.ready).wait_for(
                state="visible", timeout=120000 if login.mode == "manual" else self.login_wait_ms
            )
            await self.settle()
            if (
                not 200 <= self.net.statuses.get("login", 0) < 400
                or self.net.target(self.page.url) not in self.path_ids
            ):
                raise Missing("login_unconfirmed")
            self.report["login"] = "CONFIRMED"
        finally:
            self.net.armed = None

    async def scan(self) -> Row:
        raw = await self.page.locator(CONTROLS).evaluate_all(SCAN)
        controls = []
        links: list[int] = []
        unknown = 0
        for index, (kind, available, required, eligible, _, url, *_) in enumerate(raw, 1):
            kind = kind if kind in TYPES else "other"
            controls.append(
                dict(
                    id=index,
                    kind=kind,
                    available=bool(available),
                    required=bool(required),
                    eligible=bool(eligible),
                )
            )
            if not url or not available:
                continue
            path = self.net.target(url)
            if path in self.path_ids:
                links.append(self.path_ids[path])
            else:
                unknown += 1
                self.net.suggest("link", path)
        forms = await self.page.locator("form").evaluate_all(
            "els => els.slice(0,101).map(el => [el.method, el.action])"
        )
        if len(forms) > 100 or len(raw) == 300 and await self.page.locator(CONTROLS).count() > 300:
            self.net.gaps["sampling_limit"] += 1
        for method, action in forms:
            if method == "post" and isinstance(action, str):
                self.net.suggest("form", self.net.target(action))
        return dict(
            forms=len(forms),
            shape=hashlib.sha256(json.dumps(raw).encode()).hexdigest(),
            controls=controls,
            links=sorted(set(links)),
            unapproved_links=unknown,
        )

    async def exercise(self, index: int, shape: str) -> bool:
        view = await self.scan()
        if view["shape"] != shape or index > len(view["controls"]):
            raise Missing("control_changed")
        control = view["controls"][index - 1]
        if not control["eligible"]:
            raise Missing("not_editable")
        # Keep the exact DOM element. Never restore by ordinal after navigation or replacement.
        item = await self.page.locator(CONTROLS).nth(index - 1).element_handle()
        location = self.page.url
        kind = control["kind"]
        if (
            item is None
            or not await item.evaluate(
                "(el, args) => document.querySelectorAll(args[0])[args[1]] === el",
                [CONTROLS, index - 1],
            )
            or (await self.scan())["shape"] != shape
        ):
            raise Missing("control_changed")

        async def value() -> Any:
            if kind == "checkbox":
                return await item.is_checked()
            if kind == "select":
                return await item.evaluate("el => el.selectedIndex")
            return await item.input_value()

        async def apply(sample: Any) -> None:
            if kind == "checkbox":
                await item.set_checked(sample)
            elif kind == "select":
                await item.select_option(index=sample)
            else:
                await item.fill(sample)

        initial = await value()
        if kind == "checkbox":
            sample: Any = not initial
        elif kind == "select" and initial in (0, 1):
            sample = 1 - initial
        elif kind in ("text", "textarea", "search") and initial == "":
            sample = "TestOS"
        else:
            raise Missing("not_empty_or_private")
        try:
            await apply(sample)
            await self.settle()
            matched = bool(await value() == sample)
        finally:
            if (
                self.page.url != location
                or not await item.evaluate("el => el.isConnected")
                or self.net.expired
            ):
                raise Missing("field_restore_unconfirmed")
            await apply(initial)
            await self.settle()
            if await value() != initial or (await self.scan())["shape"] != shape:
                raise Missing("field_restore_unconfirmed")
        return matched

    async def survey(self) -> None:
        for i, view in enumerate(self.plan.views, 1):
            node: Row = dict(page=i, state="INCOMPLETE", exercises=[])
            self.report["pages"].append(node)
            await self.page_at(i)
            node.update(await self.scan())
            measures = await self.page.evaluate(MEASURE)
            if len(measures) != len(FIELDS) or not all(
                type(v) in (int, float) and 0 <= v < 1e9 for v in measures
            ):
                raise Missing("invalid_measurement")
            node["metrics"] = dict(zip(FIELDS, measures, strict=True))
            if node["metrics"]["controls"] > 300 or node["metrics"]["images"] > 500:
                self.net.gaps["sampling_limit"] += 1
            node["state"] = "LOADED"
            for ident in view.exercises:
                ok = await self.exercise(ident, node["shape"])
                node["exercises"].append(dict(id=ident, matched=ok))
                if self.net.target(self.page.url) != view.path:
                    raise Missing("unexpected_location")
            self.checkpoint()

    async def interact(self, action: Interaction) -> bool:
        await self.page_at(action.page)
        target = await self.visible(action.target)
        evidence = self.page.locator("css=" + action.appears)
        if await evidence.is_visible():
            raise Missing("effect_already_visible")
        if action.action == "click":
            await target.click()
        elif action.action == "check":
            await target.check()
        elif action.action == "select":
            await target.select_option(value=action.sample)
        else:
            if await target.get_attribute("type") in ("password", "file", "hidden"):
                raise Missing("unsupported_field")
            await target.fill(action.sample)
        await self.settle()
        if self.net.target(self.page.url) not in self.path_ids:
            raise Missing("unexpected_location")
        if self.plan.login:
            await self.visible(self.plan.login.ready)
        result = bool(await evidence.is_visible())
        await self.page_at(action.page)
        if await evidence.is_visible():
            raise Missing("reset_unconfirmed")
        return result

    async def readback(self, ref: Readback) -> str:
        await self.page_at(ref.page)
        field = await self.visible(ref.field)
        value = await field.evaluate(
            "el => el.matches('input,select,textarea') ? "
            "(el.type==='password'?'':el.value) : el.innerText"
        )
        if not isinstance(value, str) or not 0 < len(value.strip()) <= 512:
            raise Missing("readback_missing")
        return value.strip()

    async def trial(self) -> None:
        trial = self.plan.trial
        if trial is None:
            return
        if (
            self.net.errors
            or self.net.gaps
            or self.plan.requests - self.net.requests < 10
            or not all(self.report["checks"] + self.report["interactions"])
            or not all(e["matched"] for p in self.report["pages"] for e in p["exercises"])
        ):
            raise Missing("unsafe_trial_baseline")
        marker = "TestOS" + secrets.token_hex(8)

        async def rows() -> Any:
            await self.page_at(trial.listing)
            return self.page.locator("css=" + trial.rows).filter(
                has=self.page.get_by_text(marker, exact=True)
            )

        if await (await rows()).count():
            raise Missing("non_unique_marker")
        await self.page_at(trial.form)
        field = await self.visible(trial.field)
        if await field.input_value() or await field.get_attribute("type") not in ("text", None):
            raise Missing("not_empty")
        await field.fill(marker)
        await self.settle()
        if (
            self.net.gaps
            or self.net.errors
            or await field.input_value() != marker
            or self.net.target(self.page.url) != self.plan.views[trial.form - 1].path
        ):
            raise Missing("unsafe_trial")
        submit = await self.visible(trial.submit)
        # Durable before dispatch. Never retry a write after a lost response.
        self.report.update(trial="UNKNOWN", recovery="REQUIRED", marker=marker)
        self.checkpoint()
        self.net.arm("create", marker)
        try:
            await submit.click()
            await self.settle()
        finally:
            self.net.armed = None
        if not 200 <= self.net.statuses.get("create", 0) < 400:
            raise Missing("create_unconfirmed")
        found = await rows()
        if await found.count() != 1 or not await found.is_visible():
            raise Missing("record_unconfirmed")
        self.report["trial"] = "OBSERVED"
        self.checkpoint()
        self.net.arm("remove", marker)
        try:
            await found.locator("css=" + trial.remove).click()
            await self.settle()
        finally:
            self.net.armed = None
        if (
            not 200 <= self.net.statuses.get("remove", 0) < 400
            or await (await rows()).count()
            or self.net.errors
            or self.net.gaps
        ):
            raise Missing("cleanup_unconfirmed")
        self.report["recovery"] = "ABSENCE_OBSERVED"
        self.report.pop("marker")

    async def visit(self, page: Any, credentials: tuple[str, str] | None) -> None:
        self.page = page
        await connect_page(page, self.net)
        await self.login(credentials)
        await self.perform()

    async def perform(self) -> None:
        await self.survey()
        for action in self.plan.interactions:
            self.report["interactions"].append(await self.interact(action))
        for rule in self.plan.checks:
            actual = await self.readback(rule.source)
            expected = await self.readback(rule.other) if rule.other else rule.expected
            self.report["checks"].append(actual == expected)
        await self.trial()
        await self.settle()


async def connect_page(
    page: Any, net: Transport, *, notice: Callable[[str], None] | None = None
) -> None:
    page.set_default_timeout(7000)
    page.set_default_navigation_timeout(18000)
    cdp = await page.context.new_cdp_session(page)
    net.frame = (await cdp.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
    await cdp.send("Network.enable")
    await cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    await cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})

    async def intercept(event: Row) -> None:
        await net.handle(cdp, event)

    cdp.on("Fetch.requestPaused", intercept)

    def gap(kind: str) -> None:
        net.gaps[kind] += 1

    def incident(kind: str) -> None:
        net.errors[kind] += 1

    page.on("pageerror", lambda _e: incident("page_error"))
    page.on(
        "console", lambda m: (notice or incident)("console_error") if m.type == "error" else None
    )
    page.on("popup", lambda _p: gap("popup"))
    page.on("download", lambda _d: gap("download"))
    page.on("websocket", lambda _w: gap("socket"))
    page.on("requestfailed", lambda _r: gap("request_failed"))


@asynccontextmanager
async def isolated_browser(executable: str, manual: bool = False) -> AsyncIterator[Any]:
    from playwright.async_api import async_playwright

    async with (
        await asyncio.start_server(discard, "127.0.0.1", 0) as sink,
        async_playwright() as driver,
    ):
        port = sink.sockets[0].getsockname()[1]
        browser = await driver.chromium.launch(
            headless=not manual,
            executable_path=executable,
            chromium_sandbox=True,
            args=[
                f"--proxy-server=http://127.0.0.1:{port}",
                "--proxy-bypass-list=<-loopback>",
                "--disable-quic",
                "--disable-background-networking",
                "--disable-extensions",
                "--disable-sync",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            ],
        )
        try:
            yield browser
        finally:
            with suppress(Exception):
                await browser.close()


async def execute(
    plan: WebPlan,
    executable: str,
    credentials: tuple[str, str] | None,
    progress: Callable[[Row], None],
    suggestions: list[str],
    *,
    visitor: Callable[[WebPlan, Boundary, Callable[[Row], None]], Visit] = Visit,
) -> Row:
    net = Boundary(
        plan, await asyncio.wait_for(asyncio.to_thread(resolve, site_host(plan.origin)), 12)
    )
    visit = visitor(plan, net, progress)
    async with isolated_browser(
        executable, bool(plan.login and plan.login.mode == "manual")
    ) as browser:
        try:
            async with asyncio.timeout(plan.seconds):
                context = await browser.new_context(accept_downloads=False, service_workers="block")
                page = await context.new_page()
                await visit.visit(page, credentials)
        except Missing as exc:
            visit.report["stop"] = str(exc)
        except TimeoutError:
            visit.report["stop"] = "time_budget"
        except Exception:
            visit.report["stop"] = "browser_incomplete"
        finally:
            net.closed = True
        if net.pending:
            net.gaps["pending"] += 1
    visit.checkpoint()
    visit.report.pop("marker", None)  # An unresolved synthetic ID stays in the local checkpoint.
    suggestions.extend(net.hints)
    return visit.report
