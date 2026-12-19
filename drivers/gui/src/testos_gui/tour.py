"""Local approved state traversal. Unlisted page data never enters the application map."""

import asyncio
import hashlib
import json
import os
import platform
import re
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .exercises import SELECTOR, SNAPSHOT, Exercise, WatchedExercise, discover, exercise
from .inspection import local_origin, observe
from .observations import results

Record = dict[str, Any]
AXE_SHA = "880970c081707360e64f34cea25ff91892f5bc95675b0776925b9709dd8a68bb"
DEFAULT_AXE = "work/ui-tools/node_modules/axe-core/axe.min.js"
ROUTE = re.compile(r"/(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(?:/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*/?)?")
ENGINE = Literal["chromium", "firefox", "webkit"]
THEME = Literal["light", "dark"]
VIEW = Literal["desktop", "mobile"]
SIZES = {"desktop": (1366, 768), "mobile": (390, 844)}


class Toggle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: str
    test_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    aria_digest: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    ordinal: int | None = Field(default=None, ge=0, le=499)
    dialog_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,60}$")


class Tour(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    origin: str
    pages: list[str] = Field(min_length=1, max_length=20)
    assets: list[str] = Field(default_factory=list, max_length=80)
    toggles: list[Toggle | Exercise | WatchedExercise] = Field(default_factory=list, max_length=10)
    engines: list[ENGINE] = Field(default=["chromium"], min_length=1, max_length=3)
    themes: list[THEME] = Field(default=["light"], min_length=1, max_length=2)
    views: list[VIEW] = Field(default=["desktop"], min_length=1, max_length=2)
    depth: int = Field(default=2, ge=0, le=5)
    max_pages: int = Field(default=6, ge=1, le=20)
    discover: bool = False
    pixels: bool = False
    axe: bool = False
    data_revision: str = Field(default="unspecified", pattern="^[a-zA-Z0-9_-]{1,64}$")

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if local_origin(self.origin) != self.origin:
            raise ValueError("Canonical loopback origin required")
        paths = self.pages + self.assets
        if any(len(p) > 160 or not ROUTE.fullmatch(p) for p in paths):
            raise ValueError("Only simple absolute paths are accepted")
        for values in (
            paths,
            self.views,
            self.themes,
            self.engines,
            [(t.path, t.test_id) for t in self.toggles],
            [(t.path, t.ordinal) for t in self.toggles if t.ordinal is not None],
        ):
            if len(set(values)) != len(values):
                raise ValueError("Duplicate entries")
        if sum(t.repeat if isinstance(t, Exercise) else 1 for t in self.toggles) > 12:
            raise ValueError("Interaction budget exceeded")
        for t in self.toggles:
            if isinstance(t, Exercise):
                continue
            if (t.aria_digest is None) != (t.ordinal is None) or (t.aria_digest and t.dialog_id):
                raise ValueError("Invalid component selection")
        if any(t.path not in self.pages for t in self.toggles):
            raise ValueError("Toggle outside approved pages")
        return self


def fixtures(broken: bool) -> dict[str, str]:
    css = "main{width:180vw}h1{margin-left:60px}" if broken else ""
    js = "<script>throw Error('fixture')</script>" if broken else ""
    stop = 'onclick="event.preventDefault()"' if broken else ""

    def doc(body: str) -> str:
        return f"""<!doctype html><html lang="en"><title>Orders</title>
        <style>body{{font:18px Arial;padding:2rem;background:#fff;color:#112}}
        @media(prefers-color-scheme:dark){{body{{background:#112;color:#fff}}a{{color:#91d6ff}}}}
        {css}</style><main>{body}</main></html>"""

    return {
        "/": doc('<h1>Orders</h1><a href="/orders">Orders</a>'),
        "/orders": doc(f"""<h1>Order list</h1><a href="/">Home</a>
            <details data-testid="filters"><summary {stop}>Filter</summary>
            <p>Open orders</p></details>{js}"""),
    }


# No labels, URLs or input values retained. Only return indices into approved lists.
STRUCTURE = """({pages,ids,dialogs})=>{
 const all=document.querySelectorAll(
 "a[href],button,input:not([type=hidden]),textarea,select,summary,[role=tab]");
 const items=[], links=[];
 for(const e of Array.from(all).slice(0,500)){
   const tag=e.tagName.toLowerCase();
   const index=tag==='a'?pages.indexOf(e.href):-1;
   if(tag==='a')links.push(index);
   let i=tag==='summary'?ids.indexOf(e.parentElement.dataset.testid):
      tag==='button'?ids.indexOf(e.dataset.testid):-1;
   if(i>=0 && !!dialogs[i] !== (tag==='button')) i=-1;
   items.push([tag,i,index,!!e.disabled,!!e.parentElement.open]);
 }
 return {items,links,total:all.length,
   outside:Array.from(all).slice(0,500).filter(e=>{
    const r=e.getBoundingClientRect();
    return r.width>0 && r.height>0 && (r.left<0 || r.right>innerWidth);
   }).length,frames:document.querySelectorAll('iframe').length,
   blank:!document.body.innerText.trim()&&!document.querySelector('img,svg,canvas,input,video'),
   clipped:Array.from(document.querySelectorAll("button,label,h1,h2")).slice(0,500)
     .filter(e=>e.clientWidth>0&&e.scrollWidth>e.clientWidth+1&&
     ['hidden','clip'].includes(getComputedStyle(e).overflowX)).length};
}"""


# Screenshot hints only. Keep page text, selectors and exact coordinates local to the DOM.
VISUAL_HINTS = """() => {
 const out=[], grid=['NW','N','NE','W','C','E','SW','S','SE'];
 const nodes=document.querySelectorAll('body *');
 for (let i=0;i<Math.min(1500,nodes.length)&&out.length<12;i++){
   const el=nodes[i];
   if(el.closest('[data-private],[contenteditable],input,select,textarea,iframe,[hidden]'))
     continue;
   const r=el.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
   if(!r.width||!r.height||x<0||y<0||x>=innerWidth||y>=innerHeight)continue;
   const style=getComputedStyle(el);
   if(style.visibility!=='visible'||style.opacity==='0')continue;
   const region=grid[Math.floor(x*3/innerWidth)+3*Math.floor(y*3/innerHeight)];
   if(el.matches('button,a[href],[role=button],[role=link]')&&style.pointerEvents!=='none'){
     const hit=document.elementFromPoint(x,y);
     if(hit&&!el.contains(hit))out.push(['overlap',region]);
   }
   if(!['hidden','clip'].includes(style.overflowX)||style.textOverflow==='ellipsis'||
      !el.clientWidth||el.scrollWidth<=el.clientWidth+1)continue;
   const range=document.createRange();
   for(const child of el.childNodes){
     if(child.nodeType!==Node.TEXT_NODE||!child.textContent.trim())continue;
     range.selectNodeContents(child);
     const text=range.getBoundingClientRect();
     if(text.right>r.right+1||text.left<r.left-1){out.push(['clipping',region]);break}
   }
 }
 return out.slice(0,12);
}"""


# Keep user-facing content transient. Only a fingerprint leaves the driver.
CANDIDATES = """()=>Array.from(document.querySelectorAll(
 'a[href],button,input:not([type=hidden]),textarea,select,summary,[role=tab]'
 )).slice(0,500).map((el,index)=>{
 const tag=el.tagName.toLowerCase(),test=el.dataset.testid;
 if(tag==='summary' && el.parentElement.tagName==='DETAILS' && !el.parentElement.open)
   return [index,'details',el.parentElement.dataset.testid,null];
 if(tag!=='button'||el.disabled||el.form||el.hasAttribute('formaction'))return null;
 const id=el.getAttribute('aria-controls');
 if(test && id && el.type==='button' && document.getElementById(id)?.tagName==='DIALOG')
   return [index,'dialog',test,id];
 if(el.getAttribute('aria-expanded')==='false')
   return [index,'expand',(el.getAttribute('aria-label')||el.textContent).trim().slice(0,256),id];
 return null;
 }).filter(Boolean)"""


def candidates(raw: list[Any], path: str) -> list[Toggle]:
    offered = []
    for index, kind, key, dialog in raw:
        if not key:
            continue
        try:
            if kind == "expand":
                sha = hashlib.sha256(json.dumps([index, key, dialog]).encode()).hexdigest()
                offered.append(
                    Toggle(path=path, test_id=f"aria-{index}", aria_digest=sha, ordinal=index)
                )
            else:
                offered.append(Toggle(path=path, test_id=key, dialog_id=dialog))
        except ValueError:
            continue
    return offered


class Probe:
    def __init__(self, plan: Tour, path: str, mock: dict[str, str] | None, axe: str | None):
        self.plan, self.path, self.mock, self.axe = plan, path, mock, axe
        self.links: list[int] = []
        self.resources: set[str] = set()
        self.info: Record = {}
        self.label_hints: dict[str, str] | None = None
        self.image: bytes | None = None
        self.interacting = False
        self.interrupted = False
        self.rechecking = False
        self.initial: str | None = None
        self.gaps: list[str] = []
        self.stage: Callable[[str], None] | None = None

    def allowed(self, url: str, first: bool) -> bool:
        if first:
            return url == self.plan.origin + self.path
        path = url.removeprefix(self.plan.origin)
        if path in self.plan.assets:
            return True
        if (
            self.plan.discover
            and len(self.resources) < 40
            and len(path) <= 160
            and ROUTE.fullmatch(path)
            and path not in self.plan.pages
        ):
            self.resources.add(path)
        return False

    async def collect(self, page: Any) -> None:
        if self.stage:
            self.stage("layout")
        operations = [t for t in self.plan.toggles if t.path == self.path]
        interactive = any(isinstance(t, Exercise) for t in operations)
        if interactive:
            self.initial = (await page.evaluate(SNAPSHOT, None))[0]
        if self.rechecking:
            return
        ids = [t.test_id if isinstance(t, Toggle) else "" for t in operations]
        dialogs = [t.dialog_id if isinstance(t, Toggle) else None for t in operations]
        args = {
            "pages": [self.plan.origin + p for p in self.plan.pages],
            "ids": ids,
            "dialogs": dialogs,
        }
        await page.evaluate("document.fonts.ready.then(()=>true)")
        state = await page.evaluate(STRUCTURE, args)
        self.links = state.pop("links")
        self.info.update(state)
        if self.plan.discover or interactive or any(t.ordinal is not None for t in operations):
            offered = candidates(await page.evaluate(CANDIDATES), self.path)
            choices = (
                await discover(page, self.path, self.label_hints)
                if self.plan.discover or interactive else []
            )
            self.info["candidates"] = [
                t.model_dump_json(exclude_none=True) for t in [*offered, *choices][:30]
            ]
            if len(offered) + len(choices) > 30:
                self.info["more_candidates"] = len(offered) + len(choices) - 30
            if choices and self.plan.discover:
                self.info["results"] = await results(page)
                fields = await page.evaluate(
                    """([selector,indices])=>{
                    const all=document.querySelectorAll(selector);
                    const forms=Array.from(document.forms).slice(0,32);
                    return indices.filter(i=>all[i] && forms.includes(all[i].form)).map(i=>
                        [i,forms.indexOf(all[i].form),!!all[i].required ||
                            all[i].getAttribute('aria-required')==='true']);
                    }""",
                    [SELECTOR, [a.ordinal for a in choices[:30] if a.kind != "button"]],
                )
                self.info["fields"] = [
                    [i, form, required]
                    for i, form, required in fields[:30]
                    if type(i) is int and type(form) is int and 0 <= form < 32
                    and type(required) is bool
                ]
                positions = await page.evaluate(
                    """([selector,indices])=>{
                    const all=document.querySelectorAll(selector);
                    return indices.filter(i=>all[i]).map(i=>{
                        const r=all[i].getBoundingClientRect();
                        return [i,Math.round(r.x+scrollX),Math.round(r.y+scrollY),
                            all[i].matches(':disabled') ||
                            !!all[i].closest('[aria-disabled=true]')];
                    })
                }""",
                    [SELECTOR, [a.ordinal for a in choices[:30]]],
                )
                self.info["positions"] = [
                    [i, x, y, d]
                    for i, x, y, d in positions
                    if type(d) is bool
                    and all(type(v) is int and abs(v) < 1000000 for v in (i, x, y))
                ]
            for pos, op in enumerate(operations):
                if isinstance(op, Exercise):
                    if any(t.digest == op.digest and t.test_id == op.test_id for t in choices):
                        state["items"][op.ordinal][1] = pos
                elif op.aria_digest and op.ordinal is not None and op in offered:
                    state["items"][op.ordinal][1] = pos
        if self.plan.discover:
            possible = await page.evaluate("""()=>Array.from(document.links).slice(0,150)
                .filter(a=>a.origin===location.origin && !a.search && !a.hash && !a.download)
                .map(a=>a.pathname.slice(0,161))""")
            self.info["suggested_pages"] = list(
                dict.fromkeys(
                    v
                    for v in possible
                    if isinstance(v, str)
                    and len(v) <= 160
                    and ROUTE.fullmatch(v)
                    and v not in self.plan.pages
                    and v not in self.plan.assets
                )
            )[:15]
        busy = page.locator('[aria-busy="true"]:visible')
        if await busy.count():
            await asyncio.sleep(0.8)
            self.info["busy_after_800ms"] = await busy.count()
        if state["frames"]:
            self.gaps.append("frames_not_explored")
        if state["total"] > 500:
            self.gaps.append("controls_truncated")
        if self.plan.axe:
            if self.axe is None:
                self.gaps.append("axe_unavailable")
            else:
                try:
                    await page.evaluate(self.axe + "\n;void 0")
                    self.info["axe"] = await page.evaluate("""async ()=>{
                        const r=await axe.run({runOnly:{type:'rule',values:[
                        'color-contrast','label','button-name','image-alt']}});
                        return {violations:r.violations.map(v=>[v.id,v.nodes.length]),
                                incomplete:r.incomplete.length}
                    }""")
                    if self.info["axe"]["incomplete"]:
                        self.gaps.append("axe_incomplete")
                except Exception:
                    self.gaps.append("axe_failed")
        if self.plan.pixels:
            mask = page.locator("input,textarea,select,[contenteditable],[data-private],iframe")

            async def shot() -> bytes:
                return bytes(
                    await page.screenshot(
                        mask=[mask], animations="disabled", caret="hide", timeout=2000
                    )
                )

            first = await shot()
            hints = await page.evaluate(VISUAL_HINTS)
            await asyncio.sleep(0.12)
            if first == await shot():
                self.image = first
                self.info["visual_hints_v1"] = [
                    [kind, cell] for kind, cell in hints[:12]
                    if kind in ("clipping", "overlap")
                    and cell in ("NW", "N", "NE", "W", "C", "E", "SW", "S", "SE")
                ]
            else:
                self.gaps.append("unstable_pixels")
        if self.stage and operations:
            self.stage("controls")
        checks: list[Record] = []
        self.info["checks"] = checks
        if interactive:
            self.interacting = True
            await page.context.set_offline(True)
        for i, name in enumerate(ids):
            op = operations[i]
            if interactive and (self.interrupted or (checks and checks[-1]["result"] != "PASS")):
                break
            if isinstance(op, Exercise):
                action: Record = {
                    "id": i,
                    "kind": op.kind,
                    "ordinal": op.ordinal,
                    "executed": False,
                    "result": "UNTESTED",
                }
                checks.append(action)
                if op.ordinal >= len(state["items"]) or state["items"][op.ordinal][1] != i:
                    self.gaps.append("control_changed")
                    break
                try:
                    reason = await exercise(page, op, action, lambda: self.interrupted)
                    await asyncio.sleep(0.15)
                    if self.interrupted:
                        action["result"] = "UNTESTED"
                        break
                    if reason:
                        self.gaps.append(reason)
                        break
                except Exception:
                    self.gaps.append("interaction_incomplete")
                    break
                continue
            element = page.locator(f'details[data-testid="{name}"]')
            summary = element.locator(":scope > summary")
            dialog = dialogs[i]
            if dialog:
                element = page.locator(f'dialog[id="{dialog}"]')
                summary = page.locator(
                    f'button[type="button"][data-testid="{name}"][aria-controls="{dialog}"]'
                )
            if op.aria_digest:
                if op not in candidates(await page.evaluate(CANDIDATES), self.path):
                    self.gaps.append("control_changed")
                    if interactive:
                        break
                    continue
                summary = page.locator(
                    "a[href],button,input:not([type=hidden]),textarea,select,summary,[role=tab]"
                ).nth(op.ordinal)
                element = summary
            check: Record = {
                "id": i,
                "kind": "aria" if op.aria_digest else "dialog" if dialog else "details",
                "executed": False,
                "result": "UNTESTED",
            }
            checks.append(check)
            if (
                await element.count() != 1
                or await summary.count() != 1
                or sum(item[1] == i for item in state["items"]) != 1
                or await element.get_attribute("open", timeout=500) is not None
            ):
                self.gaps.append("precondition")
                continue
            try:
                await summary.click(timeout=1200)
                check["executed"] = True
                if op.aria_digest:
                    await asyncio.sleep(0.15)
                    opened = await element.get_attribute("aria-expanded", timeout=500) == "true"
                else:
                    opened = await element.get_attribute("open", timeout=500) is not None
                check["opened"] = opened
                if opened:
                    after = await page.evaluate(STRUCTURE, args)
                    check["expanded_items"] = after["items"]
                    check["new_controls"] = max(0, after["total"] - state["total"])
                    if check["new_controls"]:
                        self.gaps.append("nested_controls_not_verified")
                    self.links.extend(dest for dest in after["links"] if dest not in self.links)
                if opened and dialog:
                    await page.keyboard.press("Escape")
                    await asyncio.sleep(0.15)
                elif opened:
                    if op.aria_digest and await summary.get_attribute("aria-expanded") != "true":
                        self.gaps.append("control_changed")
                        break
                    await summary.click(timeout=1200)
                if op.aria_digest:
                    await asyncio.sleep(0.15)
                    closed = op in candidates(await page.evaluate(CANDIDATES), self.path)
                else:
                    closed = await element.get_attribute("open", timeout=500) is None
                check["closed"] = closed
                check["result"] = "PASS" if opened and closed else "FAIL"
                if not closed:
                    self.gaps.append("restore_failed")
                    break
            except Exception:
                self.gaps.append("interaction_incomplete")
                break


async def traverse(
    browser: Any,
    plan: Tour,
    profile: str,
    view: str,
    theme: str,
    mock: dict[str, str] | None,
    axe: str | None,
    images: dict[str, bytes],
    progress: Callable[[Record], None] | None = None,
    label_hints: dict[str, str] | None = None,
) -> Record:
    width, height = SIZES[view]
    queue = deque([(0, 0)])
    seen = {0}
    rows: list[Record] = []
    edges = []
    while queue and len(rows) < plan.max_pages:
        index, depth = queue.popleft()
        path = plan.pages[index]
        key = f"{profile}-p{index}"
        probe = Probe(plan, path, mock, axe)
        probe.label_hints = label_hints
        if progress:
            context_info = {
                "profile": profile,
                "page": index,
                "visited": len(rows),
                "total": len(plan.pages),
            }

            def stage(name: str, info: Record = context_info) -> None:
                progress({**info, "stage": name})

            probe.stage = stage
            stage("navigate")

        async def visit(target: Probe) -> Record:
            context = await browser.new_context(
                viewport={"width": width, "height": height},
                color_scheme=theme,
                device_scale_factor=1,
                locale="en-US",
                timezone_id="UTC",
                reduced_motion="reduce",
                accept_downloads=False,
                service_workers="block",
            )
            try:
                page = await context.new_page()
                return await observe(page, plan.origin + target.path, sample=False, probe=target)
            finally:
                await context.close()

        result = await visit(probe)
        if probe.interacting:
            recheck = Probe(plan, path, mock, None)
            recheck.rechecking = True
            verification = await visit(recheck)
            recovered = (
                not verification["gaps"]
                and verification["navigation"] == "loaded"
                and probe.initial is not None
                and recheck.initial == probe.initial
            )
            probe.info["fresh_state"] = recovered
            checks = probe.info.get("checks", [])
            if not recovered:
                probe.gaps.append("restore_failed")
            if result["gaps"] or not recovered:
                for check in checks:
                    if check["result"] == "PASS":
                        check["result"] = "UNTESTED"
            for i, op in enumerate(t for t in plan.toggles if t.path == path):
                if not any(c["id"] == i for c in checks):
                    checks.append(
                        {
                            "id": i,
                            "kind": op.kind if isinstance(op, Exercise) else "toggle",
                            "executed": False,
                            "result": "UNTESTED",
                            "reason": "prior_step",
                        }
                    )
        if plan.discover:
            probe.info["suggested_assets"] = sorted(probe.resources)
        result["gaps"].extend(probe.gaps)
        result["actions_executed"] = sum(c["executed"] for c in probe.info.get("checks", []))
        result["assertions_verified"] = sum(
            c["result"] in ("PASS", "FAIL") for c in probe.info.get("checks", [])
        )
        rows.append({"key": key, "page": index, "depth": depth, "state": probe.info, **result})
        if probe.image and result["navigation"] == "loaded":
            images[key] = probe.image
        for check in probe.info.get("checks", []):
            if check.get("opened"):
                edges.append(
                    {"from": index, "to": index, "reason": f"toggle:{check['id']}:expanded"}
                )
                if check.get("closed"):
                    edges.append(
                        {"from": index, "to": index, "reason": f"toggle:{check['id']}:restored"}
                    )
        for dest in probe.links:
            reason = "queued"
            if type(dest) is not int or not 0 <= dest < len(plan.pages):
                dest = -1
                reason = "outside_plan"
            elif dest in seen:
                reason = "known"
            elif depth >= plan.depth:
                reason = "depth_limit"
            elif len(seen) >= plan.max_pages:
                reason = "page_limit"
            else:
                seen.add(dest)
                queue.append((dest, depth + 1))
            edges.append({"from": index, "to": dest, "reason": reason})
    return {
        "profile": profile,
        "engine_version": browser.version,
        "os": platform.platform(),
        "viewport": [width, height],
        "nodes": rows,
        "edges": edges,
        "unreached": sorted(set(range(len(plan.pages))) - seen),
    }


async def run_tour(
    plan: Tour, mock: dict[str, str] | None = None,
    progress: Callable[[Record], None] | None = None,
    *, label_hints: dict[str, str] | None = None,
) -> tuple[list[Record], dict[str, bytes]]:
    from playwright.async_api import async_playwright

    axe = None
    if plan.axe:
        try:
            code = Path(os.getenv("TESTOS_AXE_PATH", DEFAULT_AXE)).read_bytes()
            if hashlib.sha256(code).hexdigest() == AXE_SHA:
                axe = code.decode()
        except OSError:
            pass
    runs: list[Record] = []
    images: dict[str, bytes] = {}
    async with async_playwright() as pw:
        for name in plan.engines:
            browser = None
            try:
                for view in plan.views:
                    for theme in plan.themes:
                        profile = f"{name}-{view}-{theme}"
                        try:
                            if not browser:
                                browser = await getattr(pw, name).launch(
                                    headless=True, timeout=15000
                                )
                            async with asyncio.timeout(90):
                                runs.append(
                                    await traverse(
                                        browser,
                                        plan,
                                        profile,
                                        view,
                                        theme,
                                        mock,
                                        axe,
                                        images,
                                        progress,
                                        label_hints,
                                    )
                                )
                        except Exception as exc:
                            runs.append(
                                {
                                    "profile": profile,
                                    "unavailable": type(exc).__name__,
                                    "nodes": [],
                                    "edges": [],
                                    "unreached": list(range(len(plan.pages))),
                                }
                            )
            finally:
                if browser:
                    await browser.close()
    return runs, images
