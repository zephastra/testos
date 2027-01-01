"""Single-record, cross-context UI verification without any database connection."""

import asyncio
import http.client
import re
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, closing
from typing import Any
from urllib.parse import parse_qsl

from testos_contracts.web_check import path_ok, site_host
from testos_contracts.web_flow import Flow, route_key
from testos_contracts.web_session import SessionPlan
from testos_kernel.web_exercise import ACCEPTED, Lifecycle, Stop
from testos_kernel.web_flow import Item, MarkedCollection, baseline, identify
from testos_kernel.web_json import decode

from . import web_boundary, web_json
from .web_boundary import STATIC, Transport
from .web_check import Missing, connect_page, isolated_browser
from .web_exercise import CONTROLS, choose_step, populate, settle
from .web_session import Choose, Session

Row = dict[str, Any]
Pairs = list[tuple[str, str]]


class Scope(Transport):
    """Only the primary tab can ever be armed. All observers use new, read-only scopes."""

    def __init__(self, plan: Flow, ip: str, limit: int):
        super().__init__(plan.origin, limit)
        self.plan = plan
        self.ip = ip
        self.pages = {plan.listing, plan.create, *plan.reads}
        self.body: Pairs = []
        self.trace: list[str] = []
        self.api = web_json.Exchange(plan.api) if plan.api else None
        self.search_path = ""
        self.search_observed = False
        self.capture_list = False
        self.observed_list: Row | None = None

    def received(self, purpose: str, status: int, data: bytes) -> None:
        if self.capture_list and purpose in ("list_read", "search_read"):
            if self.observed_list is not None or status != 200:
                raise Stop("list_response_incomplete")
            self.observed_list = decode(data, limit=4 * 1024 * 1024)
        if self.api:
            try:
                self.api.received(purpose, status, data)
            except Stop as exc:
                self.gaps[str(exc)] += 1
                raise
        if purpose == "search_read" and status == 200:
            self.search_observed = True

    def transmit(
        self, path: str, method: str, headers: Row, body: bytes
    ) -> tuple[int, list[Row], bytes]:
        headers = {**headers, "Cache-Control": "no-cache"}
        if self.plan.local:
            port = int(self.origin.rsplit(":", 1)[1])
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=6)) as conn:
                return web_boundary.exchange(conn, path, method, headers, body)
        return web_boundary.send(site_host(self.origin), self.ip, path, method, headers, body)

    def permit(self, request: Row, kind: str, payload: bytes) -> str:
        path = self.target(request["url"])
        headers = {k.lower(): v for k, v in request.get("headers", {}).items()}
        if (
            self.closed
            or self.expired
            or self.errors
            or self.gaps
            or not path_ok(path)
            or headers.keys() & {"x-http-method", "x-http-method-override", "x-method-override"}
        ):
            return ""
        if request["method"] == "GET" and not payload:
            if self.api and path == self.api.read_path and path and kind in ("XHR", "Fetch"):
                return "item_read"
            if self.search_path and path == self.search_path and kind in ("XHR", "Fetch"):
                return "search_read"
            if (
                self.capture_list
                and self.api
                and path == self.api.api.collection
                and kind in ("XHR", "Fetch")
            ):
                return "list_read"
            if path in self.pages:
                return "read"
            if path.startswith(self.plan.assets) and path.partition("?")[0].endswith(
                tuple("." + ext for ext in STATIC.get(kind, ()))
            ):
                return "static"
            return ""
        if (
            not self.armed
            or self.armed[1] != path
            or self.armed[0] in self.sent
            or len(payload) > 65536
        ):
            return ""
        effect = self.armed[0]
        content = headers.get("content-type", "")
        if self.api:
            if (
                kind not in ("Fetch", "XHR")
                or (request.get("hasPostData") and not payload)
                or not self.api.permit(effect, request["method"], path, content, payload)
            ):
                return ""
        else:
            if (
                request["method"] != "POST"
                or kind != "Document"
                or content.partition(";")[0].strip().lower() != "application/x-www-form-urlencoded"
            ):
                return ""
            try:
                fields = parse_qsl(
                    payload.decode(),
                    keep_blank_values=True,
                    strict_parsing=True,
                    errors="strict",
                    max_num_fields=128,
                )
            except ValueError:
                return ""
            if fields != self.body:
                return ""
        self.armed = None
        self.body = []
        self.sent.add(effect)
        self.trace.append(effect)
        return effect


# Only projected form values are compared, in memory. Buttons and hidden tokens are
# part of the transport check but never part of the persistent business evidence.
FORM = r"""(form,arg)=>{
 const submit=arg.submit;
 if (form.method!=='post'||form.enctype!=='application/x-www-form-urlencoded'||
     (submit && (submit.form!==form || submit.type!=='submit'||
        ['formtarget','formaction','formmethod','formenctype'].some(k=>submit.hasAttribute(k)))))
    return null;
 const data=[...new FormData(form,submit||undefined)];
 if(data.length>128||data.some(([k,v])=>typeof v!=='string'||v.length>8192))return null;
 const seen=new Set();
 const model=[];
 for(const e of form.elements){
   if(!e.name || e.disabled || ['hidden','submit','reset','button'].includes(e.type))continue;
   if(!arg.fields.includes(e.name)||['password','file'].includes(e.type))return null;
   seen.add(e.name);
   if(['radio','checkbox'].includes(e.type)&&!e.checked)continue;
   if(e.localName==='select'){
     for(const o of e.selectedOptions)model.push([e.name,o.value]);
   }else model.push([e.name,e.value]);
 }
 return {action:form.action,pairs:data,values:model,seen:[...seen].sort()};
}"""

ROWS = r"""(rows,{marker,key,cell})=>rows.map(row=>({
 cell:cell?[...row.querySelectorAll(cell)].filter(e=>e.getClientRects().length &&
    e.checkVisibility({opacityProperty:true,visibilityProperty:true})).map(e=>e.innerText.trim()):[],
 key:key?row.getAttribute(key):null,
 text:row.innerText.trim(),
 exact:[row,...row.querySelectorAll('*')].some(e=>e.getClientRects().length&&
     e.checkVisibility({opacityProperty:true,visibilityProperty:true})&&
     e.innerText?.trim()===marker),
 links:[...row.querySelectorAll('a[href]')].filter(a=>a.getClientRects().length&&
     a.checkVisibility({opacityProperty:true,visibilityProperty:true})).map(a=>a.href)
}))"""


async def values(form: Any, submit: Any, scope: Scope, path: str) -> tuple[Pairs, Row]:
    plan = scope.plan
    raw = await form.evaluate(FORM, dict(submit=submit, fields=plan.fields))
    if not raw or scope.target(raw["action"]) != path:
        raise Stop("form_unconfirmed")
    pairs = [(k, v) for k, v in raw["pairs"]]
    projected = [(k, v) for k, v in raw["values"]]
    if (
        any(k not in plan.fields + plan.hidden for k, _ in pairs)
        or [(k, v) for k, v in pairs if k in plan.fields] != projected
        or len([k for k, _ in pairs if k in plan.hidden])
        != len({k for k, _ in pairs if k in plan.hidden})
    ):
        raise Stop("form_scope_changed")
    return pairs, dict(names=raw["seen"], values=projected)


class Visit:
    def __init__(
        self,
        plan: Flow,
        browser: Any,
        ip: str,
        cookie: str,
        record: Row,
        save: Callable[[Row], None],
    ):
        self.plan = plan
        self.browser = browser
        self.ip = ip
        self.cookie = cookie
        self.record = record
        self.save = save
        self.life = Lifecycle(secrets.token_hex(10))
        self.key: str | None = None
        self.original: dict[str, str] = {}
        self.before: list[Item] = []
        self.marked: MarkedCollection | None = None
        self.client_key = plan.api.client_key if plan.api else None
        self.collection = None
        if plan.api and self.client_key and self.client_key.collection_check:
            self.collection = web_json.Collection(self.client_key, plan.api.marker)
            record["list_fields"] = len(self.client_key.collection_check.columns)
        self.expected: Row = {}
        self.chosen: dict[tuple[str, int], str] = {}
        self.rejected: set[str] = set()
        self.owned_urls: dict[str, str] = {}
        self.net = Scope(plan, ip, plan.requests)
        record.update(
            sent=self.net.trace,
            statuses=self.net.statuses,
            errors=self.net.errors,
            gaps=self.net.gaps,
        )
        self.reads = 0
        self.busy = False
        self.session: Row | None = None
        self.dialog = plan.api.dialog if plan.api else None
        if plan.api:
            record.update(
                transport="json",
                detail_read=plan.api.detail_read,
                search_read=bool(plan.api.search_read),
            )

    @asynccontextmanager
    async def tab(self, primary: bool = False) -> AsyncIterator[tuple[Any, Scope]]:
        budget = self.plan.requests - self.net.requests - self.reads
        if budget < 1:
            raise Stop("request_budget")
        net = self.net if primary else Scope(self.plan, self.ip, budget)
        context = await self.browser.new_context(
            accept_downloads=False, service_workers="block", storage_state=self.session
        )
        try:
            if self.plan.cookie:
                await context.add_cookies(
                    [
                        dict(
                            name=self.plan.cookie,
                            value=self.cookie,
                            url=self.plan.origin,
                            httpOnly=True,
                            secure=not self.plan.local,
                        )
                    ]
                )
            page = await context.new_page()

            def notice(_event: str) -> None:
                self.record["console_errors"] += 1

            await connect_page(page, net, notice=notice if self.plan.console == "record" else None)
            yield page, net
        finally:
            net.closed = True
            await context.close()
            if not primary:
                self.reads += net.requests
                self.net.limit = self.plan.requests - self.reads
                if net.errors or net.gaps or net.pending:
                    self.record["observer_errors"] += 1
                    raise Stop("observer_incomplete")

    async def goto(self, page: Any, net: Scope, path: str) -> None:
        net.pages.add(path)
        response = await page.goto(net.origin + path)
        await settle(page, net, self.plan.settle_ms)
        if not response or response.status != 200 or net.target(page.url) != path:
            raise Stop("view_unavailable")

    async def listing(self, page: Any, net: Scope, path: str, marker: str) -> list[Item]:
        filtered = path != self.plan.listing
        net.capture_list = bool(self.collection)
        net.observed_list = None
        if filtered and self.plan.api and self.plan.api.search_read:
            net.search_path = self.plan.api.search_read.replace("{sample}", marker)
        await self.goto(page, net, path)
        return await self.visible_items(page, net, marker)

    async def query(self, page: Any, net: Scope, marker: str) -> list[Item]:
        if self.plan.search:
            return await self.listing(
                page, net, self.plan.search.replace("{sample}", marker), marker
            )
        api = self.plan.api
        if not api or not api.query_form or not api.search_read:
            raise Stop("search_unconfirmed")
        field = page.locator("css=" + api.query_form.field).filter(visible=True)
        submit = page.locator("css=" + api.query_form.submit).filter(visible=True)
        if (
            await field.count() != 1
            or await submit.count() != 1
            or not await field.evaluate(
                "e=>e.localName==='input' && ['search','text'].includes(e.type)"
            )
        ):
            raise Stop("search_unconfirmed")
        await field.fill(marker)
        if await field.input_value() != marker or net.gaps or net.errors or net.pending:
            raise Stop("search_unconfirmed")
        net.search_path = api.search_read.replace("{sample}", marker)
        net.observed_list = None
        await submit.click()
        await settle(page, net, self.plan.settle_ms)
        if net.target(page.url) != self.plan.listing:
            raise Stop("search_unconfirmed")
        return await self.visible_items(page, net, marker)

    async def visible_items(self, page: Any, net: Scope, marker: str) -> list[Item]:
        ready = page.locator("css=" + self.plan.ready).filter(visible=True)
        if self.plan.api:
            from playwright.async_api import TimeoutError as BrowserTimeout

            try:
                await ready.first.wait_for(state="visible")
            except BrowserTimeout:
                raise Stop("listing_unavailable") from None
            await settle(page, net, self.plan.settle_ms)
            if net.search_path and not net.search_observed:
                raise Stop("search_unconfirmed")
        if await ready.count() != 1:
            raise Stop("listing_unavailable")
        rows = page.locator("css=" + self.plan.rows).filter(visible=True)
        limit = self.client_key.row_limit if self.client_key else 200
        if await rows.count() > limit:
            raise Stop("incomplete_listing")
        items = []
        row_key = self.dialog.row_key if self.dialog else None
        cell = self.client_key.cell if self.client_key else None
        observed = await rows.evaluate_all(ROWS, dict(marker=marker, key=row_key, cell=cell))
        if len(observed) > limit:
            raise Stop("incomplete_listing")
        for row in observed:
            keys = set()
            if cell and len(row["cell"]) == 1:
                keys.add(row["cell"][0])
            if self.dialog and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", row["key"] or ""):
                keys.add(row["key"])
            for link in [] if self.dialog else row["links"]:
                route = net.target(link)
                # Filtered results may retain search parameters in links. They can
                # corroborate an already bound key, never authorize navigation.
                if net.target(page.url) != self.plan.listing and self.key is not None:
                    route = route.partition("?")[0]
                if key := route_key(self.plan.update, route):
                    keys.add(key)
            if len(keys) != 1 or len(row["text"]) > 4096:
                raise Stop("row_identity_unavailable")
            items.append(Item(keys.pop(), row["text"], row["exact"]))
        if (
            marker
            and marker in await page.locator("body").inner_text()
            and not any(x.exact for x in items)
        ):
            raise Stop("unbound_marker")
        return items

    def owned(self, items: list[Item], marker: str) -> str:
        if self.marked:
            if self.marked.marker != marker:
                raise Stop("identity_mismatch")
            self.marked.verify(items, present=True)
            return marker
        return identify(self.original, items, marker, self.key)

    def own_rows(self, page: Any, marker: str) -> Any:
        rows = page.locator("css=" + self.plan.rows).filter(visible=True)
        if self.client_key:
            cell = page.locator("css=" + self.client_key.cell).filter(
                visible=True, has_text=re.compile(r"^\s*" + re.escape(marker) + r"\s*$")
            )
            return rows.filter(has=cell)
        return rows

    def offered(self, page: Any) -> Any:
        if not self.client_key:
            return None
        # A long list may contain thousands of irrelevant edit/delete buttons.
        # Keep the control budget on the toolbar, editor and verified new row.
        rows = self.plan.rows
        outside = page.locator(f"css=:is({CONTROLS}):not(:is({rows}, {rows} *))")
        if not self.key:
            return outside
        return outside.or_(self.own_rows(page, self.key).locator(CONTROLS))

    def bind(self, key: str) -> None:
        if self.net.api and self.net.api.key != key:
            raise Stop("response_identity_mismatch")
        if self.key is not None and self.key != key:
            raise Stop("identity_mismatch")
        self.key = key
        self.net.pages.update({self.path("update"), self.path("delete")})
        if self.net.api and self.net.api.api.detail_read:
            self.net.api.read_path = self.net.api.path("update")
        if self.dialog:
            return
        self.owned_urls = {
            self.net.origin + self.path(action): "owned:" + action
            for action in ("update", "delete")
        }

    def path(self, action: str) -> str:
        if action == "create":
            return self.plan.create
        if not self.key or self.key in self.original:
            raise Stop("record_not_owned")
        return str(getattr(self.plan, action)).replace("{id}", self.key)

    async def open_record(self, page: Any, net: Scope, action: str, marker: str) -> None:
        if net.api and net.api.api.detail_read:
            net.api.key = self.key
            net.api.read_path = net.api.path(action)
        if self.dialog:
            rows = self.own_rows(page, marker)
            matches = []
            for row in await rows.element_handles():
                if (
                    self.client_key
                    or (
                        self.dialog.row_key
                        and await row.get_attribute(self.dialog.row_key) == self.key
                    )
                ) and marker in await row.inner_text():
                    matches.append(row)
            if len(matches) != 1:
                raise Stop("row_identity_unavailable")
            selector = self.dialog.edit if action == "update" else self.dialog.remove
            controls = await matches[0].query_selector_all("css=" + selector)
            if len(controls) != 1 or not await controls[0].is_visible():
                raise Stop("entry_not_unique")
            await controls[0].click()
            await settle(page, net, self.plan.settle_ms)
        else:
            await self.goto(page, net, self.path(action))

    async def compare_list(
        self,
        page: Any,
        net: Scope,
        rows: list[Item],
        marker: str,
        *,
        absent: bool,
        filtered: bool = False,
    ) -> bool:
        if not self.collection:
            return True
        if not net.observed_list:
            raise Stop("list_response_incomplete")
        expected = self.expected.get("typed", {})
        ok = self.collection.compare(
            net.observed_list, rows, marker, expected, filtered=filtered, absent=absent
        )
        net.capture_list = False
        net.observed_list = None
        if not absent:
            ok = (
                await web_json.cells_match(
                    self.own_rows(page, marker), self.collection.key, expected
                )
                and ok
            )
        return ok

    async def read(self, marker: str, *, absent: bool = False, verify: bool = False) -> Row:
        facts: Row = dict(fresh_list=False, identity=False, unchanged_neighbors=False)
        async with self.tab() as (page, net):
            items = await self.listing(page, net, self.plan.listing, marker)
            facts["fresh_list"] = True
            if absent:
                if self.key is None:
                    raise Stop("record_not_owned")
                if any(i.key == self.key or self.life.nonce in i.text for i in items):
                    if verify and self.owned(items, marker) == self.key:
                        return dict(
                            facts, identity=True, still_present=True, unchanged_neighbors=True
                        )
                    raise Stop("absence_unconfirmed")
                if self.marked:
                    self.marked.verify(items, present=False)
                elif baseline(items) != self.original:
                    raise Stop("other_rows_changed")
            else:
                self.bind(self.owned(items, marker))
            facts.update(identity=True, unchanged_neighbors=True)
            if self.collection:
                facts.update(
                    rows=len(items),
                    cells=0 if absent else self.record["list_fields"],
                    list_verified=await self.compare_list(page, net, items, marker, absent=absent),
                    response_unchanged_neighbors=True,
                )
            if self.plan.has_search:
                net.capture_list = bool(self.collection)
                matches = await self.query(page, net, marker)
                if (
                    matches
                    if absent
                    else len(matches) != 1 or not matches[0].exact or matches[0].key != self.key
                ):
                    raise Stop("search_unconfirmed")
                facts["search"] = True
                if self.collection:
                    facts["query_verified"] = await self.compare_list(
                        page, net, matches, marker, filtered=True, absent=absent
                    )
                if net.search_observed:
                    facts["search_read"] = True
            if not absent:
                path = (
                    self.plan.search.replace("{sample}", marker)
                    if self.dialog and self.plan.search
                    else self.path("update")
                )
                await self.open_record(page, net, "update", marker)
                form = await self.form(page, net, path)
                if self.plan.api:
                    observed = await web_json.snapshot(form, self.plan.api, self.plan.fields)
                    if net.api and self.plan.api.detail_read:
                        facts["detail_matched"] = net.api.check_detail(observed)
                else:
                    _, observed = await values(form, None, net, path)
                if sum(value == marker for _, value in observed["values"]) != 1:
                    raise Stop("identity_mismatch")
                facts.update(
                    reopened=True,
                    fields=len(observed["names"]),
                    matched=observed == self.expected
                    and facts.get("detail_matched", True)
                    and facts.get("list_verified", True)
                    and facts.get("query_verified", True),
                )
                if not verify and not facts["matched"]:
                    raise Stop("record_changed")
        return facts

    async def form(self, page: Any, net: Scope, path: str, *, deleting: bool = False) -> Any:
        if self.plan.api:
            selector = self.dialog.confirm if deleting and self.dialog else self.plan.api.editor
            visible = page.locator("css=" + selector).filter(visible=True)
            await visible.first.wait_for(state="visible")
            if await visible.count() != 1 or net.target(page.url) != path:
                raise Stop("form_unconfirmed")
            return await visible.element_handle()
        forms = await page.locator("form:visible").element_handles()
        matches = [
            form for form in forms if await form.evaluate("e=>e.action") == net.origin + path
        ]
        if len(matches) != 1:
            raise Stop("form_unconfirmed")
        return matches[0]

    async def submit(self, page: Any, button: Any, action: str) -> None:
        if self.rejected and action != "delete":
            raise Stop("correction_required")
        path = self.path(action)
        if self.net.target(page.url) != path or action in self.net.sent:
            raise Stop("unapproved_submission")
        if action != "create":
            await self.read(self.life.current)
        else:
            async with self.tab() as (fresh, reader):
                items = await self.listing(fresh, reader, self.plan.listing, self.life.draft)
                await self.compare_list(fresh, reader, items, self.life.draft, absent=True)
                if self.client_key:
                    self.marked = MarkedCollection(self.before, self.life.draft)
                    self.marked.verify(items, present=False)
                elif baseline(items) != self.original:
                    raise Stop("baseline_changed")
                if any(self.life.nonce in i.text for i in items):
                    raise Stop("baseline_changed")
        form = await self.form(page, self.net, path, deleting=action == "delete")
        pairs: Pairs = []
        expected: Row
        if self.plan.api:
            if not await form.evaluate(
                "(root,b)=>root.contains(b)&&b.matches('button,input[type=submit],[role=button]')",
                button,
            ):
                raise Stop("button_not_confirmed")
            if action == "delete":
                expected = dict(names=[])
            else:
                expected = await web_json.snapshot(form, self.plan.api, self.plan.fields)
                if expected["typed"].get(self.plan.api.marker) != ("text", self.life.draft):
                    raise Stop("marker_unconfirmed")
                if (
                    self.client_key
                    and action == "update"
                    and (
                        expected == self.expected
                        or not self.chosen
                        or expected["names"] != self.expected["names"]
                    )
                ):
                    raise Stop("change_unconfirmed")
        else:
            pairs, expected = await values(form, button, self.net, path)
        if action == "delete":
            marker = re.compile(
                r"(?<![a-zA-Z0-9_-])" + re.escape(self.life.current) + r"(?![a-zA-Z0-9_-])"
            )
            visible = (
                (page.locator("css=" + self.dialog.confirm) if self.dialog else page)
                .get_by_text(marker)
                .filter(visible=True)
            )
            if expected["names"] or not await visible.count():
                raise Stop("delete_not_confirmed")
        else:
            if sum(v == self.life.draft for _, v in expected["values"]) != 1:
                raise Stop("marker_unconfirmed")
            for (name, position), value in self.chosen.items():
                submitted = [v for k, v in expected["values"] if k == name]
                if position >= len(submitted) or submitted[position] != value:
                    raise Stop("selected_value_changed")
            self.chosen.clear()
            self.expected = expected
        self.record["cleanup"] = "REQUIRED"
        self.save(self.record)
        if self.net.api:
            self.net.api.expected = expected.get("typed", {})
            path = self.net.api.path(action)
        self.net.armed = (action, path)
        self.net.body = pairs
        self.busy = True
        try:
            await button.click()
            if self.net.api:
                for _ in range(40):
                    if action in self.net.sent or self.net.gaps or self.net.errors:
                        break
                    await page.wait_for_timeout(100)
            await settle(page, self.net, self.plan.settle_ms)
        finally:
            self.net.armed = None
            self.net.body = []
            if self.net.api:
                self.net.api.expected = {}
            self.busy = bool(
                self.net.pending or (action in self.net.sent and action not in self.net.statuses)
            )
        if self.net.statuses.get(action, 0) not in ACCEPTED:
            raise Stop("submission_unconfirmed")
        if not self.record["cleanup_attempted"]:
            self.life.advance(action)
        self.save(self.record)

    async def check(self, page: Any) -> None:
        action = self.life.effects[-1]
        removed = action == "delete"
        facts = await self.read(
            self.life.previous if removed else self.life.current, absent=removed, verify=True
        )
        facts["action"] = action
        self.life.checks.append(facts)
        if removed:
            if facts.get("still_present"):
                raise Stop("delete_not_reflected")
            self.record["cleanup"] = "ABSENCE_VERIFIED"
        elif not facts["matched"]:
            raise Stop("field_mismatch")
        else:
            await self.goto(page, self.net, self.plan.listing)
        self.save(self.record)

    async def recover(self, page: Any) -> None:
        if not self.net.trace:
            self.record["cleanup"] = "NOT_NEEDED"
            return
        if (
            self.busy
            or self.net.pending
            or self.net.gaps
            or self.net.errors
            or self.record["observer_errors"]
        ):
            return
        if "delete" in self.net.trace:
            if self.life.effects and self.life.effects[-1] == "delete":
                await self.read(self.life.previous, absent=True)
                self.record["cleanup"] = "ABSENCE_VERIFIED"
            return
        if (
            not self.plan.cleanup_if_interrupted
            or not self.life.current
            or self.life.effects != self.net.trace
        ):
            return
        await self.read(self.life.current)
        path = self.path("delete")
        if self.dialog:
            items = await self.listing(page, self.net, self.plan.listing, self.life.current)
            self.owned(items, self.life.current)
        await self.open_record(page, self.net, "delete", self.life.current)
        form = await self.form(page, self.net, path, deleting=True)
        buttons = await form.query_selector_all(
            "css=" + self.dialog.commit
            if self.dialog
            else "button[type=submit]:visible,input[type=submit]:visible,button:not([type]):visible"
        )
        if len(buttons) != 1:
            raise Stop("ambiguous_cleanup")
        self.record["cleanup_attempted"] = True
        await self.submit(page, buttons[0], "delete")
        await self.read(self.life.current, absent=True)
        self.record["cleanup"] = "ABSENCE_VERIFIED"

    async def drive(self, page: Any, choose: Choose, replay: list[Row] | None) -> None:
        await self.goto(page, self.net, self.plan.listing)
        async with self.tab() as (fresh, reader):
            self.before = await self.listing(fresh, reader, self.plan.listing, "")
            if self.collection:
                await self.compare_list(fresh, reader, self.before, "", absent=True)
                self.record["baseline_rows"] = len(self.before)
            if not self.client_key:
                self.original = baseline(self.before)
        self.record["baseline"] = True
        self.record["checks"] = self.life.checks
        for i in range(self.plan.steps):
            self.record["remaining_steps"] = self.plan.steps - i
            await settle(page, self.net, self.plan.settle_ms)
            decision, control = await choose_step(
                page,
                self.net,
                self.life,
                self.record,
                self.save,
                choose,
                replay,
                None if self.plan.public_local_labels else self.plan.captions,
                self.plan.samples,
                self.owned_urls,
                self.offered(page),
            )
            if self.client_key and self.life.next == "update":
                if decision.sample:
                    raise Stop("immutable_marker")
                self.life.draft = self.life.current
            self.life.intent(decision)
            if decision.op == "check":
                await self.check(page)
                if self.life.next == "done":
                    if replay is not None and len(replay) != i + 1:
                        raise Stop("replay_incomplete")
                    self.record["stop"] = ""
                    return
            elif decision.op in ("fill", "pick", "input"):
                if self.plan.api:
                    path = self.path(self.life.next)
                    form = await self.form(page, self.net, path)
                    name = await web_json.field(form, self.plan.api, self.plan.fields, control)
                    if (decision.op == "fill") != (name == self.plan.api.marker):
                        raise Stop("marker_field_required")
                    identity: list[Any] = [name, 0, self.net.origin + path]
                else:
                    identity = await control.evaluate("""e => {
                    if(!e.form || !e.name)return null;
                    const group=[...e.form.elements].filter(x=>x.name===e.name &&
                        !x.matches(':disabled') && x.type!=='hidden');
                    return [e.name,group.indexOf(e),e.form.action];
                }""")
                if (
                    not identity
                    or identity[0] not in self.plan.fields
                    or identity[1] < 0
                    or self.net.target(identity[2]) != self.path(self.life.next)
                ):
                    raise Stop("field_not_authorized")
                try:
                    await populate(control, decision, self.life.draft, self.plan.samples)
                except Stop as exc:
                    if (
                        self.plan.api
                        and str(exc)
                        in ("sample_incompatible", "choice_unavailable", "sample_rejected")
                        and (replay is None or replay[i].get("feedback") == str(exc))
                    ):
                        self.rejected.add(identity[0])
                        self.record["map"][-1]["feedback"] = str(exc)
                        continue
                    raise
                if replay is not None and replay[i].get("feedback"):
                    raise Stop("replay_changed")
                self.rejected.discard(identity[0])
                self.chosen[identity[0], identity[1]] = await control.input_value()
            elif decision.effect:
                await self.submit(page, control, decision.effect)
            elif decision.op == "click":
                if await control.evaluate("e=>e.form && e.type==='submit'"):
                    raise Stop("effect_required")
                await control.click()
            elif decision.op != "wait":
                raise Stop("invalid_choice")
        raise Stop("step_budget")


async def sign_in(
    browser: Any, ip: str, login: SessionPlan, credentials: tuple[str, str], record: Row
) -> Row:
    """Authenticate once. Keep only this origin's browser state in memory."""

    async def unused(_: Row) -> Row:
        raise Stop("unexpected_login_action")

    net = web_boundary.Boundary(login.site, ip)
    visitor = Session(login, net, lambda _: None, unused, True)
    async with asyncio.timeout(login.site.seconds):
        context = await browser.new_context(accept_downloads=False, service_workers="block")
        try:
            visitor.page = await context.new_page()
            await connect_page(visitor.page, net)
            await visitor.login(credentials)
            await visitor.settle()
            if (
                net.gaps
                or net.errors
                or net.pending
                or visitor.report["login"] != "CONFIRMED"
                or net.sent != {"login"}
            ):
                raise Stop("login_unconfirmed")
            state = await context.storage_state()
            host = site_host(login.site.origin)
            cookies = [x for x in state["cookies"] if x["domain"].lstrip(".") == host]
            origins = [x for x in state["origins"] if x["origin"] == login.site.origin]
            if not cookies and not origins:
                raise Stop("no_reusable_session")
            record["login"] = "CONFIRMED"
            return dict(cookies=cookies, origins=origins)
        finally:
            net.closed = True
            record["login_requests"] = net.requests
            await context.close()


async def run(
    plan: Flow,
    exe: str,
    cookie: str,
    record: Row,
    choose: Choose,
    save: Callable[[Row], None],
    journal: Callable[[str], None],
    replay: list[Row] | None = None,
    auth: tuple[SessionPlan, tuple[str, str]] | None = None,
) -> None:
    ip = (
        "127.0.0.1"
        if plan.local
        else await asyncio.wait_for(
            asyncio.to_thread(web_boundary.resolve, site_host(plan.origin)), 12
        )
    )
    async with isolated_browser(exe) as browser:
        visit = Visit(plan, browser, ip, cookie, record, save)
        if auth:
            login, credentials = auth
            if plan.origin != login.site.origin or plan.local or plan.cookie:
                raise Stop("wrong_login_scope")
            visit.session = await sign_in(browser, ip, login, credentials, record)
        journal("TestOS" + visit.life.nonce)
        try:
            async with visit.tab(primary=True) as (page, _):
                try:
                    async with asyncio.timeout(plan.seconds):
                        await visit.drive(page, choose, replay)
                except (TimeoutError, EOFError, Missing, Stop, KeyboardInterrupt) as exc:
                    interrupted = not isinstance(exc, Stop) or str(exc) in {
                        "agent_stopped",
                        "model_unavailable",
                        "model_budget",
                        "step_budget",
                    }
                    if interrupted and record["cleanup"] == "REQUIRED":
                        try:
                            async with asyncio.timeout(30):
                                await visit.recover(page)
                        except Exception:
                            record["cleanup"] = "REQUIRED"
                    raise
        finally:
            record.update(requests=visit.net.requests + visit.reads, pending=visit.net.pending)
            save(record)
