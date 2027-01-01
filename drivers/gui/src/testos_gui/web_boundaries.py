"""One-key form probes. Negative traffic never shares an armed writer with normal CRUD."""

import asyncio
from collections.abc import Callable
from typing import Any

from testos_contracts.web_boundaries import Boundaries
from testos_contracts.web_check import site_host
from testos_contracts.web_session import SessionPlan
from testos_kernel.web_boundaries import result
from testos_kernel.web_exercise import Stop
from testos_kernel.web_flow import MarkedCollection
from testos_kernel.web_json import decode

from . import web_boundary, web_json
from .web_check import isolated_browser
from .web_exercise import settle
from .web_flow import Row, Scope, Visit, sign_in


class Attempt(Scope):
    """A one-shot duplicate create, an unforwarded update, or a no-write required check."""

    def __init__(self, plan: Boundaries, ip: str, limit: int, case: Row):
        super().__init__(plan.flow, ip, limit)
        self.case = case
        self.messages = plan.duplicate_messages

    def permit(self, request: Row, kind: str, payload: bytes) -> str:
        if request["method"] != "GET":
            self.case["attempts"] += 1
        return super().permit(request, kind, payload)

    def transmit(
        self, path: str, method: str, headers: Row, body: bytes
    ) -> tuple[int, list[Row], bytes]:
        if method != "GET":
            if self.case["kind"] == "failed_update" and self.trace == ["update"]:
                self.case["simulated"] = True
                return 503, [dict(name="Content-Type", value="application/json")], b"{}"
            if (
                self.case["kind"] != "duplicate"
                or self.trace != ["create"]
                or self.case["forwarded"]
            ):
                raise Stop("unexpected_probe")
            self.case["forwarded"] = 1
        return super().transmit(path, method, headers, body)

    def received(self, purpose: str, status: int, data: bytes) -> None:
        if purpose not in ("create", "update"):
            return super().received(purpose, status, data)
        self.case["status"] = status
        if purpose == "create" and self.plan.api and self.plan.api.client_key:
            try:
                obj = decode(data)
            except Stop:
                return
            ack = obj.get(self.plan.api.client_key.acknowledgement)
            if type(ack) is bool:
                self.case["ack"] = ack
            self.case["reason_confirmed"] = any(
                msg in value
                for value in obj.values()
                if type(value) is str
                for msg in self.messages
            )


async def button(root: Any, label: str) -> Any:
    match = root.get_by_text(label, exact=True).filter(visible=True)
    if await match.count() != 1:
        raise Stop("action_not_unique")
    return await match.element_handle()


async def watch(page: Any, **groups: list[str]) -> Any:
    # Keep message text in the renderer. Report only newly visible, approved cues.
    return await page.evaluate_handle(
        """groups=>{
            const seen=()=>{
                const text=document.body.innerText;
                return Object.values(groups).flat().filter(m=>text.includes(m));
            };
            const prior=seen(), matches=new Set();
            const observer=new MutationObserver(()=>{
                for(const m of seen()) if(!prior.includes(m))matches.add(m);
            });
            observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true});
            return ()=>{observer.disconnect();return Object.fromEntries(
                Object.entries(groups).map(([k,terms])=>[k,terms.some(m=>matches.has(m))]))}
        }""",
        groups,
    )


class Trial:
    def __init__(self, plan: Boundaries, visit: Visit):
        self.spec = plan
        self.v = visit
        self.plan = plan.flow
        self.record = visit.record

    async def prepare(
        self, page: Any, net: Scope, marker: str, *, edit: bool = False, change: str = ""
    ) -> tuple[Any, Row]:
        api = self.plan.api
        assert api
        if edit:
            await self.v.open_record(page, net, "update", marker)
        else:
            await (await button(page, self.spec.new_button)).click()
            await settle(page, net, self.plan.settle_ms)
        form = await self.v.form(page, net, self.plan.listing)
        values = {api.marker: marker, **self.spec.defaults}
        if change:
            values[self.spec.change] = change
        if edit and await web_json.snapshot(form, api, self.plan.fields) != self.v.expected:
            raise Stop("editor_changed")
        for name, value in values.items():
            if edit and name != self.spec.change:
                continue
            nodes = await form.query_selector_all("css=" + api.controls[name])
            if (
                len(nodes) != 1
                or not await nodes[0].is_visible()
                or not await nodes[0].evaluate(
                    "el=>el.matches('textarea')||(el.tagName==='INPUT'&&el.type==='text')"
                )
            ):
                raise Stop("text_control_unavailable")
            await nodes[0].fill(value)
        await settle(page, net, self.plan.settle_ms)
        draft = await web_json.snapshot(form, api, self.plan.fields)
        if draft["typed"] != {k: ("text", v) for k, v in values.items()}:
            raise Stop("input_changed")
        save = await button(
            page.locator("css=" + api.editor).filter(visible=True), self.spec.save_button
        )
        return save, draft

    async def probe(self, kind: str) -> None:
        v = self.v
        case: Row = dict(kind=kind, attempts=0, forwarded=0)
        self.record["cases"].append(case)
        v.save(self.record)
        budget = self.plan.requests - v.net.requests - v.reads
        if budget < 1:
            raise Stop("request_budget")
        net = Attempt(self.spec, v.ip, budget, case)
        # Independent context for the attempt. All readers remain unarmed.
        shadow = Visit(self.plan, v.browser, v.ip, "", dict(console_errors=0), lambda _: None)
        shadow.session = v.session
        shadow.net = net
        marker = {"empty": "", "spaces": "   "}.get(kind, v.life.current)
        change = self.spec.alternate if v.life.current else ""
        messages = {
            "duplicate": self.spec.duplicate_messages,
            "failed_update": self.spec.failure_messages,
        }.get(kind, self.spec.required_messages)
        try:
            async with shadow.tab(primary=True) as (page, _):
                await v.goto(page, net, self.plan.listing)
                save, draft = await self.prepare(
                    page, net, marker, edit=kind == "failed_update", change=change
                )
                if v.life.current:
                    if not v.key or marker != v.key or not net.api:
                        raise Stop("record_not_owned")
                    await v.read(marker)
                    net.api.key = v.key
                    net.api.expected = draft["typed"]
                    action = "create" if kind == "duplicate" else "update"
                    net.armed = (action, net.api.path(action))
                notice = []

                async def dismiss(dialog: Any) -> None:
                    if dialog.type == "alert" and any(m in dialog.message for m in messages):
                        notice.append(True)
                    await dialog.dismiss()

                page.on("dialog", dismiss)
                notices = await watch(page, feedback=messages, success=self.spec.success_messages)
                await save.click()
                await page.wait_for_timeout(max(600, self.plan.settle_ms))
                for _ in range(70):
                    if not net.pending:
                        break
                    await page.wait_for_timeout(100)
                net.armed = None
                case.update(await notices.evaluate("read=>read()"))
                case["feedback"] = bool(case["feedback"] or notice)
        finally:
            net.armed = None
            v.reads += net.requests
            v.net.limit = self.plan.requests - v.reads
            case.update(
                errors=net.errors,
                gaps=net.gaps,
                pending=net.pending,
                console_errors=shadow.record["console_errors"],
            )
            v.save(self.record)
        expected_error = case.get("status") in (400, 409, 422, 503)
        normal = {"http_" + str(case["status"]): 1} if expected_error else {}
        if expected_error and net.errors["console_error"] == 1:
            normal["console_error"] = 1
        case["complete"] = not net.pending and not net.gaps and dict(net.errors) == normal
        if net.pending or net.expired:
            v.busy = True
            raise Stop("probe_unsettled")
        if v.life.current:
            facts = await v.read(marker, verify=True)
            case["readback"] = facts
            case["unchanged"] = facts["matched"]
            if not facts["matched"]:
                # Confirm the exact alternative before claiming overwrite or cleaning it up.
                prior = v.expected
                v.expected = draft
                try:
                    await v.read(marker)
                except Exception:
                    v.expected = prior
                    raise
                case["changed"] = True
                raise Stop("unexpected_overwrite")
        else:
            async with v.tab() as (page, reader):
                items = await v.listing(page, reader, self.plan.listing, "")
                await v.compare_list(page, reader, items, "", absent=True)
                MarkedCollection(v.before, v.life.draft).verify(items, present=False)
                case["unchanged"] = True
        case["gate"] = result(case)
        v.save(self.record)
        if not case["complete"]:
            raise Stop("probe_incomplete")

    async def confirm_prefix(self) -> None:
        """A separately approved recovery projection. Never replaces a failed assertion."""
        v = self.v
        n = self.spec.cleanup_prefix
        if not n or not v.life.current or v.net.trace != ["create", "update"]:
            return
        key = self.spec.change
        prior = v.expected
        fields = dict(prior["values"])
        fields[key] = self.spec.roundtrip[:n]
        v.expected = dict(
            names=sorted(fields),
            values=sorted(fields.items()),
            typed={k: ("text", value) for k, value in fields.items()},
        )
        try:
            facts = await v.read(v.life.current)
        except Exception:
            v.expected = prior
            return
        self.record["confirmed_prefix"] = dict(length=n, readback=facts)
        v.save(self.record)

    async def drive(self, page: Any) -> None:
        v = self.v
        plan = self.plan
        assert plan.api and v.dialog
        async with v.tab() as (fresh, reader):
            v.before = await v.listing(fresh, reader, plan.listing, "")
            await v.compare_list(fresh, reader, v.before, "", absent=True)
            self.record.update(baseline_rows=len(v.before), baseline=True, checks=v.life.checks)
        v.life.draft = "TestOS" + v.life.nonce + "-A"
        for kind in ("empty", "spaces"):
            await self.probe(kind)
        for action in ("create", "update", "delete"):
            self.record["stage"] = action
            if action == "create":
                await v.goto(page, v.net, plan.listing)
                save, draft = await self.prepare(page, v.net, v.life.draft)
                v.chosen = {(k, 0): value for k, value in draft["values"]}
            elif action == "update":
                await self.probe("duplicate")
                await self.probe("failed_update")
                v.life.draft = v.life.current
                save, _ = await self.prepare(
                    page, v.net, v.life.current, edit=True, change=self.spec.roundtrip
                )
                v.chosen = {(self.spec.change, 0): self.spec.roundtrip}
                self.record["sample_length"] = len(self.spec.roundtrip)
            else:
                await v.open_record(page, v.net, action, v.life.current)
                form = await v.form(page, v.net, plan.listing, deleting=True)
                buttons = await form.query_selector_all("css=" + v.dialog.commit)
                if len(buttons) != 1:
                    raise Stop("ambiguous_cleanup")
                save = buttons[0]
            cues = None
            if action == "update":
                cues = await watch(
                    page, success=self.spec.success_messages, length=self.spec.length_messages
                )
            self.record["map"].append(dict(decision=dict(op="click", effect=action)))
            await v.submit(page, save, action)
            if cues:
                self.record["update_notices"] = await cues.evaluate("read=>read()")
            self.record["map"].append(dict(decision=dict(op="check")))
            try:
                await v.check(page)
            except Stop as exc:
                if action == "update" and str(exc) == "field_mismatch":
                    v.save(self.record)
                    await self.confirm_prefix()
                raise
        self.record.update(stage="done", stop="")


async def finish_cleanup(v: Visit, page: Any) -> None:
    """An interrupted refresh must not cause a second deletion or hide the failure."""
    if v.record["cleanup"] != "REQUIRED":
        return
    try:
        async with asyncio.timeout(90):
            try:
                await v.recover(page)
            except Exception as exc:
                v.record["recovery_error"] = type(exc).__name__
            if (
                v.record["cleanup"] == "REQUIRED"
                and v.key
                and v.marked
                and v.net.trace.count("delete") == 1
                and not v.net.pending
                and v.net.statuses.get("delete") in (200, 201, 204)
            ):
                # The original scope may have recorded a page error after the response.
                # Verify against the original in-memory baseline in a new unarmed tab.
                facts = await v.read(v.key, absent=True)
                v.record["cleanup_readback"] = facts
                if (
                    facts.get("list_verified")
                    and facts.get("query_verified")
                    and facts.get("search_read")
                    and facts.get("rows") == len(v.before)
                ):
                    v.record["cleanup"] = "ABSENCE_VERIFIED"
    except Exception as exc:
        v.record["cleanup_error"] = type(exc).__name__


async def run(
    spec: Boundaries,
    exe: str,
    record: Row,
    save: Callable[[Row], None],
    journal: Callable[[str], None],
    auth: tuple[SessionPlan, tuple[str, str]] | None = None,
) -> None:
    plan = spec.flow
    ip = (
        "127.0.0.1"
        if plan.local
        else await asyncio.wait_for(
            asyncio.to_thread(web_boundary.resolve, site_host(plan.origin)), 12
        )
    )
    async with isolated_browser(exe) as browser:
        v = Visit(plan, browser, ip, "", record, save)
        if auth:
            login, credentials = auth
            if plan.origin != login.site.origin or plan.local:
                raise Stop("wrong_login_scope")
            v.session = await sign_in(browser, ip, login, credentials, record)
        journal("TestOS" + v.life.nonce)
        try:
            async with v.tab(primary=True) as (page, _):
                try:
                    async with asyncio.timeout(plan.seconds):
                        await Trial(spec, v).drive(page)
                except (Exception, asyncio.CancelledError, KeyboardInterrupt):
                    await finish_cleanup(v, page)
                    raise
        finally:
            record.update(requests=v.net.requests + v.reads, pending=v.net.pending)
            save(record)
