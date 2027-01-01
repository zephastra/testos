"""Agent-driven browser actions on an explicitly public disposable loopback service."""

import asyncio
import base64
import hashlib
import http.client
import json
import secrets
from collections.abc import Callable
from contextlib import closing
from typing import Any
from urllib.parse import parse_qsl

from testos_contracts.web_check import path_ok
from testos_contracts.web_exercise import Decision, Exercise
from testos_kernel.web_exercise import ACCEPTED, Lifecycle, Rows, Stop

from .web_boundary import STATIC, Transport, exchange
from .web_check import CONTROLS as BASIC_CONTROLS
from .web_check import connect_page, isolated_browser
from .web_observe import inventory
from .web_session import Choose

Row = dict[str, Any]
CONTROLS = BASIC_CONTROLS + ",[role=option],[role=combobox],[role=radio],[role=checkbox]"


class Local(Transport):
    def __init__(self, plan: Exercise):
        super().__init__(plan.origin, 500)
        self.scope = plan
        self.pages = {plan.listing, plan.create, *plan.reads}
        self.routes = {"create": plan.create}
        self.trace: list[str] = []

    def own(self, key: int) -> None:
        if type(key) is not int or key < 1 or "create" not in self.sent:
            raise Stop("invalid_key")
        token = str(key)
        if self.scope.key_encoding == "base64url-json-tuple":
            data = json.dumps([key]).encode("ascii")
            token = base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")
        for name in ("update", "delete"):
            url = getattr(self.scope, name).replace("{id}", token)
            if url in self.pages:
                raise Stop("route_collision")
            self.routes[name] = url
            self.pages.add(url)

    def permit(self, request: Row, kind: str, payload: bytes) -> str:
        path = self.target(request["url"])
        headers = {k.lower(): v for k, v in request.get("headers", {}).items()}
        if (
            self.closed
            or self.expired
            or self.gaps
            or self.errors
            or not path_ok(path)
            or headers.keys() & {"x-http-method", "x-http-method-override", "x-method-override"}
        ):
            return ""
        if request["method"] == "GET" and not payload:
            if path in self.pages:
                return "read"
            if path.startswith(self.scope.assets) and path.partition("?")[0].endswith(
                tuple("." + ext for ext in STATIC.get(kind, ()))
            ):
                return "static"
            return ""
        if (
            request["method"] != "POST"
            or not self.armed
            or kind not in ("Document", "XHR", "Fetch")
            or len(payload) > 65536
            or headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/x-www-form-urlencoded"
        ):
            return ""
        effect, sample = self.armed
        if self.routes.get(effect) != path or effect in self.sent:
            return ""
        try:
            pairs = parse_qsl(
                payload.decode("utf8"),
                keep_blank_values=True,
                strict_parsing=True,
                errors="strict",
                max_num_fields=128,
            )
        except ValueError:
            return ""
        if len(dict(pairs)) != len(pairs) or (
            effect != "delete" and (not sample or list(dict(pairs).values()).count(sample) != 1)
        ):
            return ""
        self.armed = None
        self.sent.add(effect)
        self.trace.append(effect)
        return effect

    def transmit(
        self, path: str, method: str, headers: Row, body: bytes
    ) -> tuple[int, list[Row], bytes]:
        with closing(http.client.HTTPConnection("127.0.0.1", self.scope.port, timeout=6)) as conn:
            return exchange(conn, path, method, headers, body)


# Offer only types, approved labels and constraints. Never offer URLs or current values.
OBSERVE = r"""(els,token)=>els.slice(0,160).map((el,i)=>{
 const kind=el.localName==='input'?el.type:
  (['a','textarea','select','button','summary'].includes(el.localName)?
    el.localName:el.getAttribute('role'));
 if (!el.getClientRects().length ||
     !el.checkVisibility({visibilityProperty:true,opacityProperty:true}) ||
     el.matches(':disabled,[readonly]') ||
     el.closest('[inert],[aria-disabled=true],[aria-hidden=true]') ||
     !['text','textarea','search','button','submit','a','summary','checkbox',
       'select','radio','number','date','time','datetime-local','month','combobox',
       'option'].includes(kind))
     return null;
 const label=(el.getAttribute('aria-label') || el.getAttribute('title') ||
    el.labels?.[0]?.innerText || (kind==='submit'?el.value:'') ||
    (kind==='select'?'':el.innerText) || el.placeholder || el.name || '')
     .trim().replace(/\s+/g,' ').slice(0,64);
 const range=s=>/^[0-9.:T+-]{1,32}$/.test(s)?s:null;
 const options=kind==='select'?[...el.options].slice(0,200).map((o,j)=>({
     id:j+1, label:o.label.slice(0,64),disabled:o.matches(':disabled')||o.hidden,
     selected:o.selected
 })):null;
 const row=el.closest('tr,[role=row],li,article,[role=listitem]');
 const clean=s=>s.includes(token)?'[own]':s;
 return {id:i+1,kind,label:clean(label),nearRecord:!!row?.innerText.includes(token),
   required:!!el.required,limit:el.maxLength>0?el.maxLength:null,checked:!!el.checked,
   min:range(el.min),max:range(el.max),step:range(el.step),
   group:row?[...document.querySelectorAll('tr,[role=row],li,article,[role=listitem]')]
       .indexOf(row)+1:null,
   populated:!!el.value, invalid:el.validity?.valid===false, multiple:!!el.multiple,
   submits:el.type==='submit',
   dialog:!!el.closest('dialog,[role=dialog],[aria-modal=true]'),
   selected:el.getAttribute('aria-selected')==='true',
   expanded:el.getAttribute('aria-expanded')==='true',options,
   link:el.href||'',form:el.hasAttribute('formaction')?el.formAction:(el.form?.action||'')};
}).filter(Boolean)"""


async def observe(
    page: Any,
    net: Transport,
    life: Lifecycle,
    captions: list[str] | None = None,
    owned_urls: dict[str, str] | None = None,
    scoped: Any = None,
) -> tuple[list[Row], str]:
    if net.target(page.url) not in net.pages:
        raise Stop("unapproved_view")
    controls = scoped if scoped is not None else page.locator(CONTROLS)
    if await controls.count() > 160:
        raise Stop("incomplete_page")
    items = await controls.evaluate_all(OBSERVE, "TestOS" + life.nonce)
    public: list[Row] = []
    for item in items:
        link = item.pop("link")
        form = item.pop("form")
        if link and net.target(link.split("#")[0]) not in net.pages:
            continue
        if form and net.target(form) not in net.pages:
            continue
        if owned_urls is not None:
            item["ownedTarget"] = owned_urls.get(link) or owned_urls.get(form)
        if captions is not None:
            if item["label"] not in captions and item["label"] != "[own]":
                item["label"] = ""
            for option in item["options"] or []:
                if option["label"] not in captions:
                    option["label"] = ""
        public.append(item)
    # Preserve target identity for replay without exposing paths to the assistant.
    urls = owned_urls or {}
    identity = await controls.evaluate_all(
        """els=>els.slice(0,160).map(e=>[
                        e.href,e.name,e.id,e.form?.action,e.formAction,
                        e.options?[...e.options].slice(0,200).map(o=>o.value):null])"""
    )
    if owned_urls is not None:
        # Ignore identifiers on controls that were never offered. The redirect
        # immediately after create contains an unbound key until the fresh check.
        identity = [identity[entry["id"] - 1] for entry in public]
    for item in identity:
        for index in (0, 3, 4):
            if urls and item[index]:
                address, sep, fragment = item[index].partition("#")
                item[index] = urls.get(address, address) + sep + fragment
    signature = hashlib.sha256(
        json.dumps(
            [urls.get(page.url, page.url), public, identity],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return public, signature


async def settle(page: Any, net: Transport, delay: int = 300) -> None:
    await page.wait_for_load_state("domcontentloaded")
    await page.wait_for_timeout(delay)
    for _ in range(60):
        if not net.pending:
            break
        await page.wait_for_timeout(100)
    if net.pending or net.errors or net.gaps:
        raise Stop("transport_incomplete")


async def choose_step(
    page: Any,
    net: Transport,
    life: Lifecycle,
    record: Row,
    save: Callable[[Row], None],
    choose: Choose,
    replay: list[Row] | None,
    captions: list[str] | None = None,
    examples: list[str] | None = None,
    owned_urls: dict[str, str] | None = None,
    scoped: Any = None,
) -> tuple[Decision, Any]:
    i = len(record["map"])
    controls = scoped if scoped is not None else page.locator(CONTROLS)
    targets = await controls.element_handles()
    items, signature = await observe(page, net, life, captions, owned_urls, scoped)
    stats = await inventory(page)
    if stats["truncated"] or (scoped is None and stats["controls"] > 160):
        raise Stop("incomplete_page")
    entry: Row = dict(
        view=signature,
        controls=stats["controls"],
        forms=stats["forms"],
        rows=stats["rows"],
        phase=life.next,
    )
    record["map"].append(entry)
    save(record)
    if replay is None:
        raw = await choose(
            dict(
                turn=i + 1,
                phase=life.next,
                controls=items,
                marker_prefix_length=7 + len(life.nonce),
                examples=examples or [],
                feedback=record["map"][i - 1].get("feedback") if i else None,
                verified=[c["action"] for c in life.checks],
                remaining=record.get("remaining_steps"),
                immutable_marker=scoped is not None,
            )
        )
    elif i < len(replay) and replay[i]["view"] == signature and replay[i]["phase"] == life.next:
        raw = replay[i]["decision"]
    else:
        raise Stop("replay_changed")
    try:
        decision = Decision.model_validate(raw)
    except ValueError:
        raise Stop("invalid_choice") from None
    if (
        net.gaps
        or net.errors
        or net.pending
        or (await observe(page, net, life, captions, owned_urls, scoped))[1] != signature
    ):
        raise Stop("view_changed")
    entry["decision"] = decision.model_dump(exclude_none=True)
    save(record)
    if decision.id is None:
        return decision, None
    selected = next((item for item in items if item["id"] == decision.id), None)
    if selected is None or decision.id > len(targets):
        raise Stop("control_unavailable")
    control = targets[decision.id - 1]
    if not await controls.nth(decision.id - 1).evaluate(
        "(e,original)=>e.isConnected && e===original", control
    ):
        raise Stop("control_replaced")
    return decision, control


async def populate(control: Any, decision: Decision, draft: str, examples: list[str]) -> None:
    kind = await control.evaluate("e=>e.localName==='input'?e.type:e.localName")
    if decision.op == "pick":
        if (
            kind != "select"
            or not decision.option
            or not await control.evaluate(
                """(e,i)=>!e.multiple && e.options[i] && !e.options[i].hidden &&
               !e.options[i].matches(':disabled')""",
                decision.option - 1,
            )
        ):
            raise Stop("choice_unavailable")
        await control.select_option(index=decision.option - 1)
        if await control.evaluate("e=>e.selectedIndex") != decision.option - 1:
            raise Stop("choice_rejected")
    else:
        if decision.op == "fill":
            if kind not in ("text", "textarea", "search"):
                raise Stop("sample_incompatible")
            value = draft
        elif (
            decision.example
            and decision.example <= len(examples)
            and kind in ("text", "textarea", "search")
        ):
            value = examples[decision.example - 1]
        elif decision.value and kind in ("number", "date", "time", "datetime-local", "month"):
            value = decision.value
        else:
            raise Stop("sample_incompatible")
        length = await control.evaluate("e=>e.maxLength")
        if isinstance(length, int) and 0 <= length < len(value):
            raise Stop("sample_incompatible")
        await control.fill(value)
        if await control.input_value() != value:
            raise Stop("sample_rejected")
    if not await control.evaluate("e=>e.validity.valid"):
        raise Stop("sample_rejected")


async def run(
    plan: Exercise,
    exe: str,
    cookie: str,
    choose: Choose,
    project: Callable[[], Rows],
    save: Callable[[Row], None],
    record: Row,
    replay: list[Row] | None = None,
) -> None:
    net = Local(plan)
    life = Lifecycle(secrets.token_hex(6))
    record.update(
        checks=life.checks, sent=net.trace, gaps=net.gaps, errors=net.errors, statuses=net.statuses
    )
    listing = plan.origin + plan.listing

    async with isolated_browser(exe) as browser:
        try:
            async with asyncio.timeout(plan.seconds):
                context = await browser.new_context(accept_downloads=False, service_workers="block")
                if plan.cookie:
                    await context.add_cookies(
                        [dict(name=plan.cookie, value=cookie, url=plan.origin, httpOnly=True)]
                    )
                page = await context.new_page()

                def notice(_kind: str) -> None:
                    record["console_errors"] += 1

                await connect_page(page, net, notice=notice if plan.console == "record" else None)
                await page.goto(listing)
                for i in range(plan.steps):
                    await settle(page, net)
                    decision, control = await choose_step(
                        page, net, life, record, save, choose, replay
                    )
                    life.prepare(decision, project())
                    if decision.op == "wait":
                        continue
                    if decision.op == "check":
                        response = await page.goto(listing)
                        await settle(page, net)
                        if not response or response.status != 200 or page.url != listing:
                            raise Stop("listing_unavailable")
                        # A toast or a form default is not a record in the refreshed list.
                        cells = await page.locator(
                            "tr td:visible,tr th:visible,[role=cell]:visible,"
                            "[role=gridcell]:visible,"
                            "[role=rowheader]:visible,li:visible,[role=listitem]:visible"
                        ).all_inner_texts()
                        values = [cell.strip() for cell in cells]
                        text = await page.locator("body").inner_text()
                        if not text.strip() or (life.current and not cells):
                            raise Stop("listing_unavailable")
                        if (
                            not life.current
                            and (await observe(page, net, life))[1] != record["map"][0]["view"]
                        ):
                            raise Stop("empty_view_changed")
                        life.checked(
                            bool(life.current and values.count(life.current) == 1),
                            bool(life.previous and life.previous in text)
                            or (not life.current and "TestOS" + life.nonce in text),
                            project(),
                        )
                        if life.next == "done":
                            if replay is not None and len(replay) != i + 1:
                                raise Stop("incomplete_replay")
                            record["stop"] = ""
                            return
                        continue
                    if decision.op in ("fill", "input", "pick"):
                        await populate(control, decision, life.draft, [])
                    else:
                        if decision.effect:
                            net.armed = (decision.effect, life.draft)
                        try:
                            await control.click()
                            await settle(page, net)
                        finally:
                            net.armed = None
                        if decision.effect:
                            if net.statuses.get(decision.effect, 0) not in ACCEPTED:
                                raise Stop("submission_unconfirmed")
                            life.committed(decision.effect, project())
                            if decision.effect == "create" and life.key:
                                net.own(life.key)
                raise Stop("step_budget")
        finally:
            net.closed = True
            record.update(requests=net.requests, pending=net.pending)
            if net.pending:
                net.gaps["pending"] += 1
