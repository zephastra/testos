"""One ephemeral browser and one reviewed read scope for all decisions in a session."""

import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import parse_qsl

from testos_contracts.web_check import path_ok
from testos_contracts.web_session import (
    Comparison,
    DisplayGoal,
    GuidedPlan,
    PageRead,
    SessionPlan,
    Step,
)

from . import web_check, web_semantics
from .web_boundary import Boundary
from .web_check import Missing, Row, Visit
from .web_observe import FIELD, GESTURE, LINK, LIST, READ_GESTURE, inventory, sample, table_facts

Choose = Callable[[Row], Awaitable[Row]]
STAMP = """e=>[e.tagName,e.id,e.getAttribute('role'),e.getAttribute('type'),
 e.getAttribute('aria-label'),e.closest('a')?.href,
 e.matches('input,textarea')?'':e.innerText.slice(0,512)]"""


def accepts(rule: PageRead, path: str) -> bool:
    route, _, query = path.partition("?")
    if (
        route not in rule.paths
        or len(path) > 320
        or not path_ok(path)
        or (rule.length and len(path) != rule.length)
    ):
        return False
    if rule.query == "none":
        return not query
    pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True)
    if len(dict(pairs)) != len(pairs):
        return False
    if rule.query == "generated":
        return True
    return bool(pairs) and all(
        not value
        or value in rule.values.get(key, [])
        or (key in rule.integers and value.isdigit() and 1 <= int(value) <= rule.integers[key])
        for key, value in pairs
    )


class Session(Visit):
    def __init__(
        self,
        plan: SessionPlan,
        net: Boundary,
        progress: Callable[[Row], None],
        choose: Choose,
        interactive: bool = False,
    ):
        super().__init__(plan.site, net, progress)
        self.scope = plan
        self.choose = choose
        self.interactive = interactive
        self.guide = plan.guide if isinstance(plan, GuidedPlan) else None
        if self.guide:
            self.pending_ms = self.login_wait_ms = self.guide.wait_ms
            self.net.page_read = self.page_read
            self.report["page_reads"] = [0] * len(self.guide.reads)
        self.done: set[int] = set()
        self.surveyed: set[int] = set()
        self.landing_scrolls = 0
        self.checks: list[str] = []
        self.report.update(states=[], actions=[], comparison={}, decisions=[], paused=False)

    def page_read(self, path: str) -> bool:
        if not self.guide or (
            self.plan.login and not 200 <= self.net.statuses.get("login", 0) < 400
        ):
            return False
        page = self.path_ids.get(self.net.target(self.page.url))
        counts = self.report["page_reads"]
        for i, rule in enumerate(self.guide.reads):
            if page == rule.page and counts[i] < rule.limit and accepts(rule, path):
                counts[i] += 1
                return True
        return False

    async def open(self, path: str) -> None:
        await super().open(path)
        if (
            self.guide
            and self.guide.login_shape
            and self.plan.login
            and path == self.plan.login.page
            and (await self.scan())["shape"] != self.guide.login_shape
        ):
            raise Missing("login_page_changed")

    async def login(self, credentials: tuple[str, str] | None) -> None:
        from playwright.async_api import TimeoutError as BrowserTimeout

        if not self.guide:
            return await super().login(credentials)
        self.page.set_default_navigation_timeout(self.guide.wait_ms)
        self.page.set_default_timeout(min(30000, self.guide.wait_ms))
        try:
            await super().login(credentials)
            if not self.plan.login:
                return
            self.report["login"] = "UNCONFIRMED"
            if self.current() != 1:
                raise Missing("unexpected_location")
            await self.page.locator("input[type=password]:visible").first.wait_for(state="hidden")
            if self.guide.landing_text:
                marker = self.page.get_by_text(self.guide.landing_text, exact=True).filter(
                    visible=True
                )
                top = await self.page.evaluate("scrollY")
                try:
                    for _ in range(self.scope.scrolls):
                        if await marker.count() or await self.page.evaluate(
                            "scrollY+innerHeight>=document.scrollingElement.scrollHeight-1"
                        ):
                            break
                        await self.page.evaluate(
                            "scrollBy({top:innerHeight*0.9,behavior:'instant'})"
                        )
                        self.landing_scrolls += 1
                        await self.settle()
                    await marker.wait_for(state="visible", timeout=self.guide.wait_ms)
                finally:
                    await self.page.evaluate("y=>scrollTo({top:y,behavior:'instant'})", top)
            await self.guard(1)
            self.report["login"] = "CONFIRMED"
        except BrowserTimeout:
            raise Missing("access_denied" if self.net.expired else "login_unconfirmed") from None

    def current(self) -> int:
        number = self.path_ids.get(self.net.target(self.page.url))
        if not number:
            raise Missing("unexpected_location")
        return number

    async def guard(self, page: int) -> None:
        await self.settle()
        if self.current() != page:
            raise Missing("page_changed")
        if self.net.gaps or self.net.errors:
            raise Missing("incomplete_page")
        if (
            self.guide
            and self.plan.login
            and await self.page.locator("input[type=password]:visible").count()
        ):
            raise Missing("signin_form_visible")
        view = self.plan.views[page - 1]
        for marker in (self.plan.login.ready if self.plan.login else None, view.ready):
            if marker and not await self.page.locator("css=" + marker).is_visible():
                raise Missing("ready_marker_missing")

    async def observe(self, page: int, *, sweep: bool = False) -> Row:
        await self.guard(page)
        state = await inventory(self.page)
        state.update(page=page, scrolls=0, reached_bottom=False)
        if self.guide:
            state["hidden_tables"] = (
                await self.page.locator("table,[role=table],[role=grid]")
                .filter(visible=False)
                .count()
            )
        if sweep and self.scope.scrolls:
            origin = await self.page.evaluate("window.scrollY")
            try:
                initial = self.landing_scrolls if page == 1 else 0
                state["scrolls"] = initial
                for _ in range(self.scope.scrolls - initial):
                    if await self.page.evaluate(
                        "scrollY+innerHeight>=document.scrollingElement.scrollHeight-1"
                    ):
                        break
                    await self.page.evaluate("scrollBy({top:innerHeight*0.9,behavior:'instant'})")
                    await self.guard(page)
                    current = await inventory(self.page)
                    if current["controls"] > state["controls"]:
                        state["inventory"] = current["inventory"]
                    for key, value in current.items():
                        if key != "inventory":
                            state[key] = max(value, state[key])
                    state["scrolls"] += 1
                state["reached_bottom"] = await self.page.evaluate(
                    "scrollY+innerHeight>=document.scrollingElement.scrollHeight-1"
                )
            finally:
                await self.page.evaluate("y=>scrollTo({top:y,behavior:'instant'})", origin)
            await self.guard(page)
        self.report["states"].append(state)
        if sweep:
            for url in await self.page.locator("a[href]").evaluate_all(
                "els=>els.slice(0,300).map(e=>e.href)"
            ):
                if isinstance(url, str):
                    path = self.net.target(url)
                    if path not in self.path_ids:
                        self.net.suggest("link", path)
        self.checkpoint()
        return state

    async def locate(self, step: Step) -> Any:
        loc = (
            self.page.get_by_text(step.text, exact=True)
            if step.text
            else self.page.locator("css=" + (step.target or "html"))
        )
        if step.kind == "wait":
            return None
        if self.guide and step.kind in ("click", "hover"):
            loc = loc.filter(visible=True)
        if await loc.count() != 1 or not await loc.is_visible() or not await loc.is_enabled():
            return None
        return await loc.element_handle()

    async def link(self, number: int, step: Step) -> Any:
        assert self.guide and step.destination
        loc = self.page.get_by_text(self.guide.links[str(number)], exact=True).filter(visible=True)
        url = self.plan.origin + self.plan.views[step.destination - 1].path
        if await loc.count() == 1 and await loc.evaluate(LINK, url):
            return await loc.element_handle()
        return None

    async def options(self, page: int) -> tuple[list[Row], dict[int, Any]]:
        offers = []
        bindings = {}
        for number, step in enumerate(self.scope.steps, 1):
            if number in self.done or step.page != page or not self.done.issuperset(step.after):
                continue
            if step.kind == "navigate" and self.guide:
                node = await self.link(number, step)
                if not node:
                    continue
                bindings[number] = (node, await node.evaluate(STAMP))
            elif step.kind not in ("navigate", "wait"):
                node = await self.locate(step)
                if node is None:
                    continue
                if step.kind in ("click", "hover") and not await node.evaluate(GESTURE):
                    continue
                if self.guide and step.kind == "click" and not await node.evaluate(READ_GESTURE):
                    continue
                bindings[number] = (node, await node.evaluate(STAMP))
            offers.append(dict(id=number, kind=step.kind, title=step.title))
        return offers, bindings

    async def probe(self, step: Step, node: Any, action: Row) -> None:
        shape = await node.evaluate(FIELD)
        kind = step.kind

        async def value() -> Any:
            if kind == "select":
                return await node.evaluate("e=>e.selectedIndex")
            if kind == "check":
                return await node.is_checked()
            return await node.input_value()

        async def apply(v: Any) -> None:
            if kind == "select":
                await node.select_option(index=v)
            elif kind == "check":
                await node.set_checked(v)
            else:
                await node.fill(v)

        if shape["type"] not in ("text", "search", "textarea", "number", "checkbox", "select-one"):
            raise Missing("unsupported_field")
        before = await value()
        target = sample(shape, kind, before)
        self.report["recovery"] = "REQUIRED"
        self.checkpoint()
        try:
            await apply(target)
            await self.settle()
            if await value() != target or not await node.evaluate("e=>e.validity.valid"):
                raise Missing("probe_not_accepted")
        finally:
            if (
                self.current() != step.page
                or self.net.expired
                or not await node.evaluate("e=>e.isConnected")
                or not await node.evaluate("(e,s)=>document.querySelector(s)===e", step.target)
                or (await node.evaluate(FIELD))["type"] != shape["type"]
            ):
                raise Missing("restore_unconfirmed")
            await apply(before)
            await self.settle()
            if await value() != before or await node.evaluate(FIELD) != shape:
                raise Missing("restore_unconfirmed")
            self.report["recovery"] = "RESTORED"
            action["restored"] = True

    async def act(self, step: Step, binding: Any, action: Row) -> None:
        destination = step.destination or step.page
        if step.appears and await self.page.locator("css=" + step.appears).is_visible():
            raise Missing("effect_already_visible")
        if step.kind == "navigate":
            if self.guide:
                node, stamp = binding
                current = await self.link(action["id"], step)
                if (
                    not current
                    or not await node.evaluate("(e,n)=>e===n", current)
                    or await node.evaluate(STAMP) != stamp
                ):
                    raise Missing("control_changed")
            await self.page_at(destination)
        elif step.kind == "wait":
            loc = (
                self.page.get_by_text(step.text, exact=True)
                if step.text
                else self.page.locator("css=" + str(step.target))
            )
            await loc.wait_for(state="visible")
        else:
            node, stamp = binding
            current = await self.locate(step)
            if (
                not current
                or not await node.evaluate("(e,other)=>e===other", current)
                or await node.evaluate(STAMP) != stamp
            ):
                raise Missing("control_changed")
            if step.kind == "scroll":
                changed = await node.evaluate("""e=>{
                    const start=e.scrollTop;
                    e.scrollBy({top:e.clientHeight*0.9,behavior:'instant'});
                    return e.scrollTop>start;
                }""")
                if not changed:
                    raise Missing("scroll_limit")
            elif step.kind in ("click", "hover"):
                await self.gesture(node, destination, hover=step.kind == "hover")
            else:
                await self.probe(step, node, action)
        if step.appears:
            await self.visible(step.appears)
        if destination != step.page:
            await self.page.wait_for_url(self.plan.origin + self.plan.views[destination - 1].path)
            ready = self.plan.views[destination - 1].ready
            if ready:
                await self.visible(ready)
        await self.guard(destination)

    async def gesture(self, node: Any, destination: int, *, hover: bool = False) -> None:
        if not await node.evaluate(GESTURE):
            raise Missing("unsupported_gesture")
        if self.guide and not hover and not await node.evaluate(READ_GESTURE):
            raise Missing("unsupported_gesture")
        href = await node.evaluate("e=>e.closest('a[href]')?.href")
        if href and self.net.target(href) != self.plan.views[destination - 1].path:
            raise Missing("unapproved_link")
        if hover:
            await node.hover()
        else:
            await node.click()

    async def read_table(
        self, rule: Comparison | DisplayGoal, node: Any = None, *, state: Row | None = None
    ) -> tuple[Any, Row]:
        table = self.page.locator(
            web_semantics.TABLES if isinstance(rule, DisplayGoal) else "css=" + rule.table
        )
        if self.guide:
            table = table.filter(visible=True)
            if state is not None:
                state["visible_matches"] = await table.count()
            if await table.count() > 1:
                raise Missing("ambiguous_table")
        if await table.count() != 1 or not await table.is_visible():
            raise Missing("table_not_ready")
        args = rule.model_dump(include={"key", "field", "part", "opener", "caption"})
        if isinstance(rule, DisplayGoal):
            args.update(opener=web_semantics.ENTRIES, byLabel=True)
        if self.guide:
            args["guided"] = True
            if state is not None:
                raw = await table.evaluate(
                    LIST, dict(**args, inspect=True, labels=self.guide.labels)
                )
                state["table"] = table_facts(raw, len(self.guide.labels))
                if state["table"]["truncated"]:
                    raise Missing("ambiguous_table")
                if self.checks:
                    state["inspection"] = await web_semantics.inspect(
                        table, dict(**args, labels=self.guide.labels), self.checks
                    )
        result = await table.evaluate_handle(LIST, dict(**args, node=node))
        error = await (await result.get_property("error")).json_value()
        if error:
            raise Missing(
                error
                if error
                in {
                    "column_missing_or_ambiguous",
                    "no_data_rows",
                    "ambiguous_table",
                    "identity_missing_or_ambiguous",
                    "value_missing_or_ambiguous",
                    "detail_not_confirmed",
                    "row_changed",
                }
                else "table_unconfirmed"
            )
        opener = (await result.get_property("node")).as_element()
        values = await result.evaluate(
            "r=>({key:r.key,value:r.value,count:r.count,source:r.source})"
        )
        if values["source"] not in ("column", "definition"):
            raise Missing("value_missing_or_ambiguous")
        if not opener or not await opener.evaluate(GESTURE):
            raise Missing("detail_not_confirmed")
        if self.guide and not await opener.evaluate(READ_GESTURE):
            raise Missing("detail_not_confirmed")
        if self.guide:
            href = await opener.evaluate("e=>e.closest('a[href]')?.href")
            if (
                href
                and self.net.target(href)
                != self.plan.views[(rule.destination or rule.page) - 1].path
            ):
                raise Missing("detail_not_confirmed")
        values["opener"] = await opener.evaluate(STAMP)
        return opener, values

    async def compare(self, rule: Comparison | DisplayGoal, binding: Any) -> None:
        node, before = binding
        _, observed = await self.read_table(rule, node)
        if before != observed:
            raise Missing("row_changed")
        comparison = self.report["comparison"]
        comparison.update(unique=True, rows=before["count"])
        if isinstance(rule, DisplayGoal):
            comparison.update(list_source=before["source"], unique_entry=True)
            panel = self.page.locator(web_semantics.PANELS).filter(visible=True)
        else:
            panel = self.page.locator("css=" + rule.detail)
        if await panel.count() and await panel.first.is_visible():
            raise Missing("detail_already_visible")
        dest = rule.destination or rule.page
        path = ""
        if rule.detail_read:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", before["key"]):
                raise Missing("unsupported_record_key")
            path = rule.detail_read.replace("{id}", before["key"])
            if not path_ok(path) or path in self.net.allowed:
                raise Missing("invalid_detail_read")
        self.checkpoint()
        if path:
            self.net.detail_fetch = path
        try:
            await self.gesture(node, dest)
            await self.settle()
            await panel.first.wait_for(state="visible")
            await self.guard(dest)
            if self.net.detail_fetch:
                raise Missing("bound_read_missing")
            comparison["opened"] = True
            self.checkpoint()
            if await panel.count() != 1:
                raise Missing("ambiguous_detail")
            if isinstance(rule, DisplayGoal):
                comparison.update(dialog_count=1)
                fields = await panel.evaluate(web_semantics.DETAIL, [rule.key, rule.field])
                if fields:
                    comparison.update(detail_source="label_pairs")
            else:
                key = panel.locator("css=" + rule.detail_key)
                value = panel.locator("css=" + rule.detail_field)
                if (
                    await key.count() != 1
                    or await value.count() != 1
                    or not await key.is_visible()
                    or not await value.is_visible()
                ):
                    raise Missing("detail_field_missing")
                fields = await panel.evaluate(
                    """(p,[k,v])=>{
                if(!p.contains(k)||!p.contains(v)||k.contains(v)||v.contains(k)||
                   [k,v].some(e=>e.matches('input,textarea,select')||
                     !e.checkVisibility({opacityProperty:true,visibilityProperty:true})))
                    return null;
                return [k.innerText.trim(),v.innerText.trim()];
            }""",
                    [await key.element_handle(), await value.element_handle()],
                )
            if (
                not isinstance(fields, list)
                or len(fields) != 2
                or not all(isinstance(v, str) and 0 < len(v) <= 512 for v in fields)
            ):
                raise Missing("detail_field_missing")
            comparison["same_record"] = before["key"] == fields[0]
            if not comparison["same_record"]:
                raise Missing("identity_mismatch")
            comparison["matched"] = before["value"] == fields[1]
        finally:
            self.net.detail_fetch = None

    async def perform(self) -> None:
        from playwright.async_api import TimeoutError as BrowserTimeout

        if not self.plan.login:
            await self.page_at(1)
        number = self.current()
        idle = 0
        reoffered: set[int] = set()
        for turn in range(1, self.scope.turns + 1):
            try:
                if number not in self.surveyed:
                    view = self.plan.views[number - 1]
                    if view.ready:
                        await self.visible(view.ready)
                    if view.shape and (await self.scan())["shape"] != view.shape:
                        raise Missing("page_changed")
                state = await self.observe(number, sweep=number not in self.surveyed)
                self.surveyed.add(number)
                offers, bindings = await self.options(number)
                comparison = self.scope.compare
                reason = ""
                if (
                    comparison
                    and comparison.page == number
                    and self.done.issuperset(comparison.after)
                ):
                    try:
                        bindings[0] = await self.read_table(comparison, state=state)
                        offers.append(dict(id=0, kind="compare", title="Compare one record"))
                    except Missing as missing:
                        reason = str(missing)
                        state["table_gap"] = reason
                available = []
                if (
                    isinstance(comparison, DisplayGoal)
                    and state.get("table")
                    and not self.report["paused"]
                ):
                    available = [k for k in web_semantics.CHECKS if k not in self.checks]
                    state["available_checks"] = available
                if not offers and not self.report["paused"]:
                    # Allow a short skeleton or lazy menu to settle. Never repeat a gesture.
                    waiting = reason in ("no_data_rows", "table_not_ready", "ambiguous_table")
                    if not reason:
                        waiting = any(
                            s.page == number and i not in self.done
                            for i, s in enumerate(self.scope.steps, 1)
                        )
                    if waiting and idle < 4 and turn < self.scope.turns:
                        self.report["decisions"].append("wait_render")
                        idle += 1
                        continue
                    if not self.interactive:
                        raise Missing(reason or "no_approved_step")
                    state["waiting_for_review"] = reason or "no_approved_step"
                idle = 0
                self.checkpoint()
                payload = dict(
                    turn=turn,
                    state=state,
                    completed=sorted(self.done),
                    options=offers,
                    paused=self.report["paused"],
                )
                answer = await self.choose(payload)
                selected = answer.get("choose")
                if selected == "inspect":
                    checks = answer.get("checks")
                    if (
                        set(answer) != {"choose", "checks"}
                        or not isinstance(checks, list)
                        or not 1 <= len(checks) <= len(available)
                        or any(k not in available for k in checks)
                        or len(set(checks)) != len(checks)
                        or turn == self.scope.turns
                    ):
                        raise Missing("invalid_decision")
                    self.checks.extend(checks)
                    self.report["decisions"].append(dict(inspect=checks))
                    self.checkpoint()
                    continue
                if set(answer) != {"choose"}:
                    raise Missing("invalid_decision")
                if selected == "stop":
                    self.report["decisions"].append("stop")
                    raise Missing(reason or "stopped_by_agent")
                if self.report["paused"]:
                    if selected != "resume":
                        raise Missing("paused")
                    self.report["paused"] = False
                elif selected in ("pause", "observe", "list_controls", "wait", "read_table"):
                    self.report["paused"] = selected == "pause"
                elif type(selected) is not int or selected not in {x["id"] for x in offers}:
                    raise Missing("invalid_decision")
                self.report["decisions"].append(selected)
                self.checkpoint()
                if type(selected) is not int:
                    continue
                await self.guard(number)
                # A menu can be redrawn during a human/agent turn. Discard the
                # choice before any action. Only an identical, unique link to
                # the approved destination can be offered for a fresh choice.
                if (
                    selected > 0
                    and self.interactive
                    and self.guide
                    and self.scope.steps[selected - 1].kind == "navigate"
                    and selected not in reoffered
                    and turn < self.scope.turns
                ):
                    original, stamp = bindings[selected]
                    if not await original.evaluate("e=>e.isConnected"):
                        fresh = await self.link(selected, self.scope.steps[selected - 1])
                        if fresh is None or await fresh.evaluate(STAMP) != stamp:
                            raise Missing("control_changed")
                        reoffered.add(selected)
                        state["discarded_navigation"] = selected
                        self.report["decisions"].append("link_redrawn")
                        self.checkpoint()
                        continue
                action: Row = dict(id=selected, page=number, completed=False)
                self.report["actions"].append(action)
                self.checkpoint()
                if selected == 0 and comparison:
                    await self.compare(comparison, bindings[0])
                else:
                    await self.act(self.scope.steps[selected - 1], bindings.get(selected), action)
                number = self.current()
                self.done.add(selected)
                action.update(to=number, completed=True)
                self.checkpoint()
                if selected == 0 or (not comparison and len(self.done) == len(self.scope.steps)):
                    await self.observe(number)
                    return
            except BrowserTimeout:
                if self.net.expired:
                    raise Missing("access_denied") from None
                if self.net.gaps:
                    raise Missing("incomplete_page") from None
                raise Missing("transition_timeout") from None
        raise Missing("turn_budget")


async def run(
    plan: SessionPlan,
    executable: str,
    credentials: tuple[str, str] | None,
    progress: Callable[[Row], None],
    choose: Choose,
    hints: list[str],
    *,
    interactive: bool = False,
) -> Row:
    return await web_check.execute(
        plan.site,
        executable,
        credentials,
        progress,
        hints,
        visitor=lambda _site, net, save: Session(plan, net, save, choose, interactive),
    )
