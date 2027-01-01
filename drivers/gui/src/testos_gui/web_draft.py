"""One exact-query workflow for paged HTML forms. Untrusted pages never choose routes."""

import asyncio
import hashlib
import re
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from testos_contracts.web_check import WebPlan, path_ok, site_host
from testos_contracts.web_draft import FormIntent
from testos_contracts.web_session import SessionPlan
from testos_kernel.web_draft import Values, bind, differences, listed
from testos_kernel.web_exercise import Stop
from testos_kernel.web_json import decode, key_of, matches

from . import web_boundary
from .web_check import connect_page, isolated_browser
from .web_exercise import settle
from .web_flow import Row, sign_in


class LookupBoundary(web_boundary.Boundary):
    """One approved exact GET, distinct from the page's static read list."""

    def __init__(self, plan: WebPlan, ip: str, template: str, marker: str):
        super().__init__(plan, ip)
        query = template.partition("?")[2].split("&")
        keys = [pair.partition("=")[0] for pair in query]
        self.query_path = template.replace("{marker}", marker)
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", marker)
            or template.count("{marker}") != 1
            or not any(p.endswith("={marker}") for p in query)
            or len(set(keys)) != len(keys)
            or not path_ok(self.query_path)
        ):
            raise Stop("invalid_lookup")
        self.result: Row | None = None
        self.issued = False

    def expect_lookup(self) -> None:
        if self.issued or self.detail_fetch or self.query_path in self.allowed:
            raise Stop("ambiguous_lookup")
        self.issued = True
        self.detail_fetch = self.query_path

    def received(self, purpose: str, status: int, data: bytes) -> None:
        if purpose == "detail":
            if not self.issued or self.result is not None or status != 200:
                raise Stop("query_unconfirmed")
            self.result = decode(data, limit=4194304)

    def records(self, ack: str, rows: str, total: str | None = None) -> list[Any]:
        if (
            not self.issued
            or self.detail_fetch
            or self.pending
            or self.errors
            or self.gaps
            or not self.result
            or self.result.get(ack) is not True
        ):
            raise Stop("query_unconfirmed")
        items = self.result.get(rows)
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise Stop("query_incomplete")
        if total is not None:
            count = self.result.get(total)
            if type(count) is not int or count != len(items):
                raise Stop("query_incomplete")
        return items


async def empty_hint_signature(page: Any, selector: str, rows: Any, marker: str) -> str:
    """Only one non-interactive empty state may echo the query. Never store its text."""
    hint = page.locator("css=" + selector).filter(visible=True)
    if not marker or await rows.count() or await hint.count() != 1:
        raise Stop("ambiguous_empty_state")
    layout = await hint.evaluate(
        """(e, token) => {
        const active = 'a,button,input,select,textarea,[tabindex],[onclick],[role=option],'
            + '[role=button],[role=link],[role=row],[contenteditable=true]';
        const text = e.innerText.trim();
        if (e === document.body || e.closest(active) || e.querySelector(active)
            || e.onclick || text.length > 512 || !text.replace(token,'').trim()
            || text.split(token).length !== 2
            || document.body.innerText.split(token).length !== 2) return null;
        return [e.tagName, e.getAttribute('role'), text.replace(token, '{query}')];
    }""",
        marker,
    )
    if not layout:
        raise Stop("ambiguous_empty_state")
    return hashlib.sha256(repr(layout).encode()).hexdigest()


class Route(LookupBoundary):
    """Preflight returns a local response. The real write requires identical field bindings."""

    def __init__(self, job: "Job", limit: int):
        super().__init__(job.login.site, job.ip, job.spec.results, job.marker)
        self.job = job
        self.scope = job.spec
        self.limit = limit
        self.pages = {self.scope.listing}
        self.allowed = set(self.scope.reads)
        self.expected: Values = []
        self.capture = False

    def permit(self, request: Row, kind: str, payload: bytes) -> str:
        path = self.target(request["url"])
        method = request["method"]
        if self.gaps or self.errors or self.closed or self.expired:
            return ""
        if method == "GET":
            return super().permit(request, kind, payload)
        if (
            not self.armed
            or self.armed[1] != path
            or kind not in ("Fetch", "XHR")
            or len(payload) > 65536
            or self.pending != 1
        ):
            return ""
        action = self.armed[0]
        self.armed = None
        self.job.save()
        headers = {k.lower(): v for k, v in request.get("headers", {}).items()}
        if action in self.job.row["sent"] or headers.keys() & {
            "x-http-method",
            "x-method-override",
            "x-http-method-override",
        }:
            return ""
        if action == "delete":
            if self.capture or method != "DELETE" or payload or request.get("hasPostData"):
                return ""
        else:
            if (
                method != ("POST" if action == "create" else self.scope.method)
                or headers.get("content-type", "").partition(";")[0].strip().lower()
                != "application/json"
            ):
                return ""
            if self.capture:
                self.job.names = bind(payload, self.expected)
                return "intercepted"
            if not matches(payload, dict(zip(self.job.names, self.expected, strict=True))):
                return ""
        self.sent.add(action)
        self.job.row["sent"].append(action)
        self.job.save()
        return action

    def transmit(
        self, path: str, method: str, headers: Row, body: bytes
    ) -> tuple[int, list[Row], bytes]:
        if self.capture and method != "GET":
            return 200, [dict(name="Content-Type", value="application/json")], b"{}"
        return super().transmit(path, method, {**headers, "Cache-Control": "no-cache"}, body)

    def received(self, purpose: str, status: int, data: bytes) -> None:
        super().received(purpose, status, data)
        if purpose in self.sent:
            self.job.row["statuses"][purpose] = status
            if (
                status not in (200, 201, 204)
                or decode(data).get(self.scope.acknowledgement) is not True
            ):
                raise Stop("write_unconfirmed")
            self.job.row["acknowledged"].append(purpose)
            self.job.save()


async def click(root: Any, caption: str) -> None:
    node = root.get_by_role("button", name=caption, exact=True)
    if await node.count() != 1:
        raise Stop("ambiguous_button")
    await node.click(timeout=5000)


async def controls(root: Any) -> tuple[list[Any], list[Row], Values]:
    fields = await root.locator("input:visible,select:visible,textarea:visible").element_handles()
    shape = []
    values = []
    if not 1 <= len(fields) <= 40:
        raise Stop("form_size")
    for field in fields:
        info = await field.evaluate("""e=>({type:e.type,required:e.required,max:e.maxLength??null,
            label:e.labels?.[0]?.firstChild?.textContent?.trim()?.slice(0,80)??'',
            options:e.options?[...e.options].slice(0,201).map(o=>[o.value,o.disabled]):[],
            name:e.name||e.id||e.placeholder||'',state:e.type==='checkbox'?String(e.checked):e.value})""")
        kind = info["type"]
        if kind not in (
            "text",
            "textarea",
            "number",
            "date",
            "time",
            "datetime-local",
            "select-one",
            "checkbox",
        ):
            raise Stop("unsupported_control")
        value = info.pop("state")
        values.append(
            ("bool", value.capitalize())
            if kind == "checkbox"
            else ("number" if kind == "number" else "text", value)
        )
        shape.append(info)
    return fields, shape, values


class Job:
    def __init__(
        self,
        spec: FormIntent,
        login: SessionPlan,
        ip: str,
        browser: Any,
        session: Row,
        row: Row,
        checkpoint: Callable[[], None],
        fingerprint: Callable[[Any], str],
        draft: Row | None,
    ):
        self.spec = spec
        self.login = login
        self.ip = ip
        self.browser = browser
        self.session = session
        self.row = row
        self.save = checkpoint
        self.pin = fingerprint
        self.draft = draft
        self.marker = "TestOS" + secrets.token_hex(10)
        self.reference = "UT" + secrets.token_hex(8)
        self.identity = ""
        self.empty_baseline: str | None = None
        self.names: list[str] = draft["names"] if draft else []
        self.expected: Values = []
        self.shape = ""
        self.binding: Row = {}
        self.busy = False

    @asynccontextmanager
    async def view(self) -> AsyncIterator[tuple[Any, Route]]:
        remaining = 180 - self.row["requests"]
        if remaining <= 0:
            raise Stop("request_budget")
        net = Route(self, remaining)
        context = await self.browser.new_context(
            accept_downloads=False, service_workers="block", storage_state=self.session
        )
        try:
            page = await context.new_page()
            page.set_default_timeout(6000)
            await connect_page(page, net)
            response = await page.goto(self.spec.origin + self.spec.listing, timeout=18000)
            await self.wait(page, net)
            if not response or response.status != 200:
                raise Stop("page_unavailable")
            yield page, net
        finally:
            net.closed = True
            await context.close()
            self.row["requests"] += net.requests
            if net.gaps or net.errors or net.pending:
                self.row["incidents"].append(
                    dict(gaps=net.gaps, errors=net.errors, pending=net.pending)
                )
            self.busy = bool(net.pending and net.sent)
            self.save()

    async def wait(self, page: Any, net: Route) -> None:
        await settle(page, net, self.spec.settle_ms)
        if net.target(page.url) != self.spec.listing:
            raise Stop("navigation_changed")

    async def form(self, page: Any) -> Any:
        root = page.locator("css=" + self.spec.editor).filter(visible=True)
        if await root.count() != 1:
            raise Stop("ambiguous_editor")
        return root

    async def fill(self, root: Any, page: Any, net: Route, editing: bool) -> Values:
        fields, shape, before = await controls(root)
        if len(fields) != len(self.spec.samples):
            raise Stop("field_count_changed")
        if not editing:
            self.shape = self.pin(shape)
            if self.draft and self.shape != self.draft["layout"]:
                raise Stop("form_changed")
        elif self.pin(shape) != self.shape:
            raise Stop("editor_changed")
        values = before.copy()
        for i, (field, item) in enumerate(zip(fields, self.spec.samples, strict=True)):
            if editing:
                if i + 1 != self.spec.change:
                    continue
                item = self.spec.replacement
            kind = shape[i]["type"]
            if type(item) is bool and kind == "checkbox":
                await field.set_checked(item)
                target = ("bool", str(item))
            elif type(item) is int and kind == "select-one":
                options = shape[i]["options"]
                if item > len(options) or options[item - 1][1] or not options[item - 1][0]:
                    raise Stop("option_unavailable")
                await field.select_option(index=item - 1)
                target = ("text", options[item - 1][0])
            elif isinstance(item, str) and kind not in ("checkbox", "select-one"):
                text = {"@marker": self.marker, "@reference": self.reference}.get(item, item)
                await field.fill(text)
                target = ("number" if kind == "number" else "text", text)
            else:
                raise Stop("sample_incompatible")
            values[i] = target
        await self.wait(page, net)
        _, after, actual = await controls(root)
        if self.pin(after) != self.shape or actual != values:
            raise Stop("input_changed")
        self.row["fields"] = len(fields)
        return values

    async def search(self, page: Any, net: Route, absent: bool) -> tuple[Any, Values]:
        spec = self.spec
        box = page.locator("css=" + spec.query).filter(visible=True)
        if await box.count() != 1 or not await box.evaluate(
            "e=>['text','search'].includes(e.type)"
        ):
            raise Stop("search_unavailable")
        net.expect_lookup()
        await box.fill(self.marker)
        if await box.input_value() != self.marker:
            raise Stop("search_changed")
        await click(page, spec.find)
        await self.wait(page, net)
        records = net.records(spec.acknowledgement, spec.rows, spec.total)
        total = len(records)
        rows = page.locator("css=" + spec.row).filter(visible=True)
        own = rows.filter(has=page.get_by_text(self.marker, exact=True))
        if absent:
            if total or await own.count():
                raise Stop("not_absent")
            if spec.empty_hint:
                stamp = await empty_hint_signature(page, spec.empty_hint, rows, self.marker)
                if self.row["stage"] == "initial_search":
                    self.empty_baseline = stamp
                elif self.empty_baseline != stamp:
                    raise Stop("empty_state_changed")
            elif self.marker in await page.locator("body").inner_text():
                raise Stop("not_absent")
            return None, []
        if (
            spec.empty_hint
            and await page.locator("css=" + spec.empty_hint).filter(visible=True).count()
        ):
            raise Stop("conflicting_empty_state")
        if (
            total != 1
            or await own.count() != 1
            or await rows.count() != 1
            or not isinstance(records[0], dict)
        ):
            raise Stop("not_unique")
        obj = records[0]
        key = key_of(obj, spec.identity)
        if self.identity and key != self.identity:
            raise Stop("identity_changed")
        for token, value in (("@marker", self.marker), ("@reference", self.reference)):
            if obj.get(self.names[spec.samples.index(token)]) != value:
                raise Stop("identity_changed")
        self.identity = key
        return own, listed(obj, self.names)

    async def inspected(self, page: Any, net: Route, action: str) -> Row:
        absent = action == "delete"
        current, observed = await self.search(page, net, absent)
        facts: Row = dict(action=action, present=not absent, fresh=True, query=True, identity=True)
        if not absent:
            await click(current, self.spec.edit)
            await self.wait(page, net)
            _, shape, actual = await controls(await self.form(page))
            if self.pin(shape) != self.shape:
                raise Stop("editor_changed")
            for token, value in (("@marker", self.marker), ("@reference", self.reference)):
                if actual[self.spec.samples.index(token)] != ("text", value):
                    raise Stop("editor_identity_changed")
            facts.update(
                reopened=True,
                fields=len(actual),
                api_differences=differences(observed, self.expected, self.spec.numeric),
                form_differences=differences(actual, self.expected, self.spec.numeric),
            )
        return facts

    async def verify(self, action: str) -> None:
        async with self.view() as (page, net):
            facts = await self.inspected(page, net, action)
        self.row["checks"].append(facts)
        if action == "delete":
            self.row["cleanup"] = "ABSENCE_VERIFIED"
        self.save()
        if facts.get("api_differences") or facts.get("form_differences"):
            raise Stop("field_mismatch")

    async def submit(self, page: Any, net: Route, root: Any, action: str) -> None:
        path = (
            self.spec.collection
            if action == "create"
            else self.spec.item.replace("{id}", self.identity)
        )
        if action != "create" and not self.identity:
            raise Stop("unknown_identity")
        if action == "create" and self.draft is None:
            net.capture = True
        if not net.capture:
            if self.draft is None or len(self.names) != len(self.expected):
                raise Stop("no_binding")
            if action == "create":
                self.row["cleanup"] = "REQUIRED"
            self.save()
        net.expected = self.expected
        if action != "create":
            # Some pages automatically refresh their existing exact search after saving.
            net.allowed.add(net.query_path)
        net.armed = (action, path)
        try:
            await click(root, self.spec.commit if action == "delete" else self.spec.save)
            await self.wait(page, net)
            if net.armed or (not net.capture and action not in self.row["acknowledged"]):
                raise Stop("write_unconfirmed")
        finally:
            net.armed = None

    async def remove(self) -> None:
        if self.draft is None or self.busy or "delete" in self.row["sent"]:
            raise Stop("cleanup_unsafe")
        async with self.view() as (page, net):
            current, _ = await self.search(page, net, False)
            await click(current, self.spec.remove)
            await self.wait(page, net)
            confirm = page.locator("css=" + self.spec.confirm).filter(visible=True)
            if await confirm.count() != 1:
                raise Stop("cleanup_not_confirmed")
            # Adjacent buttons can concatenate their labels with a separate visible key.
            exact = confirm.get_by_text(self.marker, exact=True).filter(visible=True)
            if await exact.count() != 1 and not re.search(
                r"(?<![a-zA-Z0-9_-])" + re.escape(self.marker) + r"(?![a-zA-Z0-9_-])",
                await confirm.inner_text(),
            ):
                raise Stop("cleanup_not_confirmed")
            await self.submit(page, net, confirm, "delete")
        await self.verify("delete")

    async def drive(self) -> None:
        self.row["stage"] = "initial_search"
        async with self.view() as (page, net):
            await self.search(page, net, True)
        self.row["baseline_absent"] = True
        self.row["stage"] = "create"
        async with self.view() as (page, net):
            await click(page, self.spec.add)
            await self.wait(page, net)
            form = await self.form(page)
            self.expected = await self.fill(form, page, net, False)
            await self.submit(page, net, form, "create")
        if self.draft is None:
            if (
                len(self.names) != len(self.expected)
                or self.row["incidents"]
                or self.spec.identity in self.names
            ):
                raise Stop("capture_incomplete")
            self.binding = dict(names=self.names, layout=self.shape)
            self.row["stage"] = "draft"
            return
        self.row["stage"] = "verify_create"
        await self.verify("create")
        self.row["stage"] = "update"
        async with self.view() as (page, net):
            facts = await self.inspected(page, net, "create")
            if facts["api_differences"] or facts["form_differences"]:
                raise Stop("record_changed")
            form = await self.form(page)
            changed = await self.fill(form, page, net, True)
            delta = differences(changed, self.expected, self.spec.numeric)
            if delta != [self.spec.change]:
                raise Stop("unexpected_edit")
            self.expected = changed
            await self.submit(page, net, form, "update")
        self.row["stage"] = "verify_update"
        await self.verify("update")
        self.row["stage"] = "delete"
        await self.remove()
        self.row["stage"] = "done"

    async def recover(self) -> None:
        # Only a confirmed write and a new independent ownership check allow deletion.
        if self.row["cleanup"] != "REQUIRED" or self.busy:
            return
        sent = self.row["sent"]
        if not sent:
            self.row["cleanup"] = "NOT_NEEDED"
            return
        if sent != self.row["acknowledged"]:
            return
        self.row["recovery"] = True
        try:
            async with asyncio.timeout(90):
                if "delete" in sent:
                    await self.verify("delete")
                elif self.row["baseline_absent"] and "create" in sent:
                    await self.remove()
        except Exception as exc:
            self.row["recovery_stop"] = str(exc) if isinstance(exc, Stop) else type(exc).__name__


async def run(
    spec: FormIntent,
    login: SessionPlan,
    creds: tuple[str, str],
    exe: str,
    row: Row,
    save: Callable[[], None],
    journal: Callable[[str, str], None],
    pin: Callable[[Any], str],
    draft: Row | None,
) -> Row:
    if spec.origin != login.site.origin:
        raise Stop("wrong_login_scope")
    ip = await asyncio.wait_for(asyncio.to_thread(web_boundary.resolve, site_host(spec.origin)), 12)
    async with isolated_browser(exe) as browser:
        session = await sign_in(browser, ip, login, creds, row)
        job = Job(spec, login, ip, browser, session, row, save, pin, draft)
        if draft is not None:
            journal(job.marker, job.reference)
        try:
            async with asyncio.timeout(480):
                await job.drive()
        except (Exception, asyncio.CancelledError, KeyboardInterrupt):
            await job.recover()
            raise
        return job.binding
