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
from typing import Any, Literal, Self, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from testos_contracts.ui_state import AccessibilityObservation, Autocomplete, FieldHint, FieldTrial

from .affordance import KINDS, Cycle, Landing, classify, confirmed_effect, gesture
from .captions import caption_digest, captions
from .dependencies import MAX_EDGES, OPENERS, TARGETS, Dependency, follow_path
from .dynamic import DynamicText, approved_pixel_changes, snapshot
from .exercises import (
    SELECTOR,
    SNAPSHOT,
    CommandExercise,
    Exercise,
    WatchedExercise,
    discover,
    exercise,
)
from .inspection import local_origin, observe
from .menu_probe import discover_icons
from .observations import results
from .session import START, RoleSession, SessionScope
from .surface import EXTENDED, capture
from .view_context import measure_view, view_suffix

Record = dict[str, Any]
AXE_SHA = "880970c081707360e64f34cea25ff91892f5bc95675b0776925b9709dd8a68bb"
DEFAULT_AXE = "work/ui-tools/node_modules/axe-core/axe.min.js"
ROUTE = re.compile(r"/(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(?:/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*/?)?")
STATIC_KINDS = {
    "stylesheet": {".css"},
    "script": {".js", ".mjs"},
    "image": {".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".avif"},
    "font": {".woff", ".woff2", ".ttf", ".otf"},
}


def static_kind(path: str, kind: str) -> bool:
    """Only suggest simple same-origin asset paths with a matching browser resource type."""
    return (
        len(path) <= 160
        and bool(ROUTE.fullmatch(path))
        and not path.endswith("/")
        and Path(path).suffix.lower() in STATIC_KINDS.get(kind, set())
    )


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


class ResourcePin(BaseModel):
    """Reviewed local dependency. A cache key is never treated as a wildcard."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    path: str
    kind: Literal["script", "stylesheet"]
    query_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    sha256: str = Field(pattern="^[a-f0-9]{64}$")

    def matches(self, address: str, kind: str) -> bool:
        path, sep, query = address.partition("?")
        if path != self.path or kind != self.kind:
            return False
        if self.query_sha256 is None:
            return not sep
        return bool(re.fullmatch("[a-f0-9]{6,64}", query)) and (
            hashlib.sha256(query.encode()).hexdigest() == self.query_sha256
        )

    def accepts(self, media: str, content: bytes) -> bool:
        allowed = (
            {"text/css"}
            if self.kind == "stylesheet"
            else {"application/javascript", "text/javascript"}
        )
        return (
            media.partition(";")[0].strip().lower() in allowed
            and hashlib.sha256(content).hexdigest() == self.sha256
        )


async def field_hints(page: Any, indices: list[int]) -> list[Record]:
    observed = await page.evaluate(
        """([selector,indices,tokens])=>{
        const all=document.querySelectorAll(selector);
        return indices.filter(i=>all[i]).map(i=>{
            const e=all[i], hint={ordinal:i, required:!!e.required ||
                e.getAttribute('aria-required')==='true'};
            // Only expose closed categories. A keyboard hint alone cannot decide purpose.
            const names = (e.getAttribute('aria-labelledby')||'').trim().split(' ');
            const name_source = names.some(n=>n && document.getElementById(n))?'reference':
                e.getAttribute('aria-label')?'aria':e.labels?.length?'label':
                e.placeholder?'placeholder':'none';
            const group=e.closest('dialog,[role=dialog]')?'dialog':e.closest('fieldset')?
                'fieldset':e.form?'form':'none';
            const keyboard=['numeric','decimal','tel','email','url','search'].includes(e.inputMode)?
                e.inputMode:'other';
            const declared=(e.getAttribute('itemprop')||'').trim().split(' ');
            const props=['email','telephone','postalCode','streetAddress','price','quantity',
                'identifier','description','url'].filter(k=>declared.includes(k));
            const scope=e.closest('search,[role=search]');
            const only=scope && scope.querySelectorAll(
                'input:not([type]),input[type=text],input[type=search],textarea,[role=searchbox]');
            const search=e.getAttribute('role')==='searchbox'||
                !!(only && only.length===1 && only[0]===e);
            hint.context={name_source,group,keyboard,search,
                property:props.length>1?'ambiguous':props[0]||'none'};
            const token=(e.autocomplete||'').split(' ').at(-1);
            if(tokens.includes(token))hint.autocomplete=token;
            if(['number','range'].includes(e.type))
                hint.bounds=[e.min||'0',e.max||'100',e.step||'1'];
            if(e.minLength>=0&&e.minLength<=524288)hint.minimum_length=e.minLength;
            if(e.maxLength>=0&&e.maxLength<=524288)hint.maximum_length=e.maxLength;
            return hint;
        });
        }""",
        [SELECTOR, indices, list(get_args(Autocomplete))],
    )
    return [FieldHint.model_validate(value).model_dump(exclude_none=True) for value in observed]


class Tour(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    origin: str
    runtime: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    explore: Literal["state-v1"] | None = None
    pages: list[str] = Field(min_length=1, max_length=128)
    assets: list[str] = Field(default_factory=list, max_length=80)
    resource_pins: list[ResourcePin] = Field(default_factory=list, max_length=80)
    landing: Landing | None = None
    chain: list[Dependency] | None = Field(default=None, max_length=MAX_EDGES)
    cycles: list[Cycle] = Field(default_factory=list, max_length=12)
    navigation_pairs: bool = Field(default=False, strict=True)
    control_context: bool = Field(default=False, strict=True)
    icon_menus: bool = Field(default=False, strict=True)
    view_context: bool = Field(default=False, strict=True)
    view_query_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    view_guard: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    field_trial: FieldTrial | None = None
    label_guard: bool | None = Field(default=None, strict=True)
    guard: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    session: SessionScope | None = None
    toggles: list[Toggle | Exercise | WatchedExercise | CommandExercise] = Field(
        default_factory=list, max_length=120
    )
    engines: list[ENGINE] = Field(default=["chromium"], min_length=1, max_length=3)
    themes: list[THEME] = Field(default=["light"], min_length=1, max_length=2)
    views: list[VIEW] = Field(default=["desktop"], min_length=1, max_length=2)
    depth: int = Field(default=2, ge=0, le=10)
    max_pages: int = Field(default=6, ge=1, le=128)
    discover: bool = False
    dynamic_text: list[DynamicText] = Field(default_factory=list, max_length=6)

    pixels: bool = False
    axe: bool = False
    data_revision: str = Field(default="unspecified", pattern="^[a-zA-Z0-9_-]{1,64}$")

    @model_serializer(mode="wrap")
    def legacy_scope(self, handler: SerializerFunctionWrapHandler) -> Record:
        data: Record = handler(self)
        if self.chain is None:
            data.pop("chain", None)
        if not self.landing:
            data.pop("landing", None)
        if not self.cycles:
            data.pop("cycles", None)
        if not self.navigation_pairs:
            data.pop("navigation_pairs", None)
        if not self.control_context:
            data.pop("control_context", None)
        if not self.icon_menus:
            data.pop("icon_menus", None)
        if not self.view_context:
            data.pop("view_context", None)
        for field in ("view_query_sha256", "view_guard"):
            if getattr(self, field) is None:
                data.pop(field, None)
        if not self.resource_pins:
            data.pop("resource_pins", None)
        if self.field_trial is None:
            data.pop("field_trial", None)
        if self.label_guard is None:
            data.pop("label_guard", None)
        if self.guard is None:
            data.pop("guard", None)
        if self.session is None:
            data.pop("session", None)
        if not self.runtime:
            data.pop("runtime", None)
        if self.explore is None:
            data.pop("explore", None)
        if not self.dynamic_text:
            data.pop("dynamic_text", None)
        return data

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if local_origin(self.origin) != self.origin:
            raise ValueError("Canonical loopback origin required")
        if any(r.path not in self.pages for r in self.dynamic_text) or len(
            {(r.path, r.tag, r.ordinal) for r in self.dynamic_text}
        ) != len(self.dynamic_text):
            raise ValueError("Dynamic text must use distinct locations on approved pages")
        if self.session:
            routes = self.session.routes
            if (
                not self.explore
                or not self.discover
                or len(self.views) * len(self.themes) != 1
                or self.pixels
                or self.dynamic_text
                or self.axe
                or self.data_revision == "unspecified"
                or START in routes
                or START in self.assets
                or len(set(routes)) != len(routes)
                or not set(self.pages) <= set(routes)
                or set(routes).intersection(self.assets)
                or any(len(p) > 160 or not ROUTE.fullmatch(p) for p in routes)
                or any(not any(static_kind(p, k) for k in STATIC_KINDS) for p in self.assets)
            ):
                raise ValueError("Invalid isolated role, route or resource scope")
        if self.chain is not None:
            if (
                not self.guard
                or self.pixels
                or self.axe
                or self.landing
                or self.session
                or len(self.themes) * len(self.views) * len(self.engines) != 1
                or len(self.toggles) != 1
                or type(self.toggles[0]) is not Exercise
                or self.toggles[0].kind not in OPENERS
                or any(
                    e.target.path != self.pages[0]
                    or e.target.kind not in TARGETS
                    or e.target.expect != "restore"
                    for e in self.chain
                )
                or any(e.target.kind not in OPENERS for e in self.chain[:-1])
            ):
                raise ValueError("Invalid dependency path")
        if self.cycles and (
            not self.explore
            or not self.discover
            or self.session
            or any(r.path not in self.pages for r in self.cycles)
            or len(set((r.path, r.ordinal) for r in self.cycles)) != len(self.cycles)
        ):
            raise ValueError("Invalid presentation-state checks")
        guarded = [op for op in self.toggles if isinstance(op, Exercise) and op.kind in KINDS]
        if self.navigation_pairs and (
            not self.explore or not self.discover or self.session or self.pixels or self.axe
        ):
            raise ValueError("Navigation pairs require an isolated discovery")
        if self.control_context and (
            not self.explore or not self.discover or self.session or self.pixels or self.axe
        ):
            raise ValueError("Control context requires an isolated discovery")
        if self.icon_menus and not self.control_context:
            raise ValueError("Icon menus require isolated control context")
        if (self.view_query_sha256 or self.view_guard) and not self.view_context:
            raise ValueError("View pins require opt-in view context")
        if self.view_context and (
            not self.control_context
            or len(self.pages) != 1
            or self.data_revision == "unspecified"
            or len(self.themes) * len(self.views) != 1
            or self.landing
            or self.cycles
            or self.field_trial
            or bool(self.view_guard) != bool(self.toggles)
            or any(not any(static_kind(p, k) for k in STATIC_KINDS) for p in self.assets)
            or (
                self.toggles
                and (
                    self.chain != []
                    or not self.guard
                    or len(self.toggles) != 1
                    or type(self.toggles[0]) is not Exercise
                    or self.toggles[0].kind not in ("multi", "icon_menu")
                )
            )
        ):
            raise ValueError("Review a single isolated view and a reversible list or menu gesture")
        if any(op.kind == "icon_menu" for op in guarded) and (
            not self.icon_menus or self.chain != []
        ):
            raise ValueError("Review one icon separately. No menu commands are allowed")
        if any(op.kind == "nav_toggle" for op in guarded) and (
            not self.navigation_pairs or self.chain is None
        ):
            raise ValueError("Review navigation pairs separately as prerequisites")
        if guarded and (
            not self.guard or self.pixels or self.axe or len(self.views) * len(self.themes) != 1
        ):
            raise ValueError("Single guarded control required")
        if bool(self.landing) != any(op.kind == "link" for op in guarded):
            raise ValueError("One explicit landing required for a link")
        if self.landing and (
            len(self.landing.path) > 160
            or not ROUTE.fullmatch(self.landing.path)
            or self.landing.path in self.assets
            or any(r.path == self.landing.path for r in self.resource_pins)
            or any(not any(static_kind(a, k) for k in STATIC_KINDS) for a in self.assets)
        ):
            raise ValueError("Invalid local landing scope")
        if any(
            op.kind == "cycle"
            and not any(r.path == op.path and r.ordinal == op.ordinal for r in self.cycles)
            for op in guarded
        ):
            raise ValueError("A cycle needs independent public expectations")
        if (self.resource_pins or self.guard) and (not self.explore or self.session):
            raise ValueError("Requires a local state map without role credentials")
        if len(self.assets) + len(self.resource_pins) > 80:
            raise ValueError("Resource limit exceeded")
        if self.guard and (len(self.pages) != 1 or len(self.toggles) != 1 or not self.discover):
            raise ValueError("Guard a single observed action")
        if self.label_guard is not None and (
            not self.guard
            or not self.axe
            or not isinstance(self.toggles[0], Exercise)
            or self.toggles[0].expect != "restore"
        ):
            raise ValueError("A label observation requires a guarded reversible check")
        if self.field_trial and (
            not self.guard
            or self.chain is not None
            or self.landing
            or self.session
            or not isinstance(self.toggles[0], Exercise)
            or self.toggles[0].expect != "restore"
            or self.toggles[0].ordinal != self.field_trial.hint.ordinal
            or self.toggles[0].kind in KINDS | {"button", "tab", "hover", "upload", "scroll"}
            or self.field_trial.recipe
            and self.toggles[0].kind not in ("text", "textarea")
        ):
            raise ValueError("Expected one reviewed field")
        paths = self.pages + self.assets + [r.path for r in self.resource_pins]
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
        if (self.runtime and not self.explore) or (self.explore and self.engines != ["chromium"]):
            raise ValueError("State maps require Chromium")
        if not self.explore and (
            max(len(self.pages), self.max_pages) > 20
            or self.depth > 5
            or len(self.toggles) > 10
            or any(isinstance(t, Exercise) and t.kind in EXTENDED for t in self.toggles)
        ):
            raise ValueError("State exploration requires explicit opt-in")
        if (
            self.explore
            and (len(self.pages) > 20 or len(self.toggles) > 10)
            and (len(self.views) * len(self.engines) * len(self.themes) > 1)
        ):
            raise ValueError("Use one profile for large maps")

        def cost(t: Toggle | Exercise) -> int:
            return t.repeat if isinstance(t, Exercise) else 1

        if sum(cost(t) for t in self.toggles) > (120 if self.explore else 12) or any(
            len(ops) > 10 or sum(cost(t) for t in ops) > 12
            for p in self.pages
            if (ops := [t for t in self.toggles if t.path == p])
        ):
            raise ValueError("Interaction budget exceeded")
        for t in self.toggles:
            if isinstance(t, CommandExercise) and (
                not self.explore
                or not self.discover
                or self.data_revision == "unspecified"
                or sum(x.path == t.path for x in self.toggles) != 1
            ):
                raise ValueError("Use one isolated command on its page and pin the data revision")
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
   const index=tag==='a'&&!e.hasAttribute('download')?pages.indexOf(e.href):-1;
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
        self.view_suffix = view_suffix(plan.view_query_sha256)
        if self.view_suffix and (mock is not None or path != plan.pages[0]):
            raise ValueError("Use the reviewed local document")
        self.links: list[int] = []
        self.session: RoleSession | None = None
        self.resources: set[str] = set()
        self.static: dict[str, str] = {}
        self.info: Record = {}
        self.label_hints: dict[str, str] | None = None
        self.captions: dict[str, dict[int, dict[str, str]]] | None = None
        self.image: bytes | None = None
        self.armed = False
        self.landed = False
        self.interacting = False
        self.interrupted = False
        self.rechecking = False
        self.initial: str | None = None
        self.gaps: list[str] = []
        self.stage: Callable[[str], None] | None = None

    def resource(self, url: str, kind: str) -> ResourcePin | None:
        if self.mock is not None or not url.startswith(self.plan.origin + "/"):
            return None
        return next(
            (
                p
                for p in self.plan.resource_pins
                if p.matches(url.removeprefix(self.plan.origin), kind)
            ),
            None,
        )

    def allowed(self, url: str, first: bool, kind: str = "") -> bool:
        if first:
            return url == self.plan.origin + self.path + self.view_suffix and (
                not self.view_suffix or kind == "document"
            )
        if not url.startswith(self.plan.origin + "/"):
            return False
        path = url.removeprefix(self.plan.origin)
        if self.resource(url, kind):
            return True
        if path in self.plan.assets:
            return not (
                self.plan.session or self.plan.guard or self.plan.view_context
            ) or static_kind(path, kind)
        if self.plan.session:
            return False
        if (
            self.plan.discover
            and len(self.resources) < 40
            and len(path) <= 160
            and ROUTE.fullmatch(path)
            and path not in self.plan.pages
        ):
            self.resources.add(path)
            if self.plan.explore and static_kind(path, kind):
                self.static[path] = kind
        return False

    async def collect(self, page: Any) -> None:
        if self.stage:
            self.stage("layout")
        operations = [t for t in self.plan.toggles if t.path == self.path]
        interactive = bool(self.plan.explore and operations) or any(
            isinstance(t, Exercise) for t in operations
        )
        rules = [rule for rule in self.plan.dynamic_text if rule.path == self.path]
        if rules or self.plan.discover:
            snap = await snapshot(page, rules, self.plan.discover)
            if snap.get("hints"):
                self.info["dynamic_candidates"] = [
                    dict(path=self.path, **hint) for hint in snap["hints"]
                ]
            if rules:
                if "error" in snap:
                    self.gaps.append(snap["error"])
                    return
                self.info["dynamic_text"] = snap["found"]
                self.initial = snap["hash"]
        if interactive and not rules:
            self.initial = (await page.evaluate(SNAPSHOT, None))[0]
        if self.plan.explore:
            self.info["surface"] = (await capture(page, SELECTOR)).model_dump()
            self.info["inventory"] = await page.evaluate("""()=>({
              forms:document.forms.length,
              tables:document.querySelectorAll('table,[role=grid],[role=table]').length,
              search:document.querySelectorAll('input[type=search],[role=search]').length,
              menus:document.querySelectorAll('nav,[role=navigation],[role=menu]').length,
              dialogs:document.querySelectorAll('dialog,[role=dialog]').length,
              canvases:document.querySelectorAll('canvas').length,
              buttons:document.querySelectorAll('button,input[type=button],input[type=submit],'+
                '[role=button]').length
            })""")
        hints = []
        icons = await discover_icons(page) if self.plan.icon_menus else []
        if icons:
            self.info["menu_icons"] = icons
        if self.plan.view_context:
            view = await measure_view(page, icons)
            self.info["view_context"] = view.model_dump()
            if self.plan.view_guard:
                target = operations[0]
                if (
                    view.signature() != self.plan.view_guard
                    or not isinstance(target, Exercise)
                    or not view.clue(target.kind, target.ordinal)
                ):
                    self.gaps.append("view_changed")
        if self.plan.explore and self.plan.discover and not self.plan.session:
            hints = await classify(
                page,
                [r for r in self.plan.cycles if r.path == self.path],
                navigation_pairs=self.plan.navigation_pairs,
                control_context=(
                    self.plan.control_context and not self.rechecking and not operations
                ),
            )
            self.info["affordances"] = hints
        if self.rechecking and self.plan.field_trial:
            field = self.plan.field_trial.hint
            approved_caption = self.plan.field_trial.caption_sha
            if (
                approved_caption
                and caption_digest((await captions(page, [field.ordinal]))[field.ordinal])
                != approved_caption
            ):
                self.gaps.append("control_changed")
                return
            if await field_hints(page, [field.ordinal]) != [field.model_dump(exclude_none=True)]:
                self.gaps.append("control_changed")
                return
        if self.rechecking:
            if self.plan.guard:
                self.info["fresh_candidates"] = (
                    [
                        option.digest
                        for option in (await discover(page, self.path, explore=True))[:30]
                    ]
                    + [v["digest"] for v in hints if "kind" in v]
                    + [v["digest"] for v in icons]
                )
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
            if self.plan.session:
                # Authenticated tours never export application-specific element identifiers.
                offered = [t for t in offered if t.aria_digest]
            choices = (
                await discover(page, self.path, self.label_hints, explore=bool(self.plan.explore))
                if self.plan.discover or interactive
                else []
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
                    if type(i) is int
                    and type(form) is int
                    and 0 <= form < 32
                    and type(required) is bool
                ]
                if self.plan.explore and not self.plan.session:
                    # Restrict both sides of the browser boundary to public native constraints.
                    self.info["field_hints_v1"] = await field_hints(
                        page,
                        [
                            a.ordinal
                            for a in choices[:30]
                            if a.kind not in ("button", "hover", "tab", "scroll", "upload")
                        ],
                    )
                if self.captions is not None:
                    self.captions[self.path] = await captions(
                        page, [v["ordinal"] for v in self.info.get("field_hints_v1", [])]
                    )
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
                if isinstance(op, Exercise) and op.kind == "icon_menu":
                    continue
                if isinstance(op, Exercise) and op.kind in KINDS:
                    if (
                        op.ordinal < len(hints)
                        and hints[op.ordinal] == dict(kind=op.kind, digest=op.digest)
                        and op.ordinal < len(state["items"])
                    ):
                        state["items"][op.ordinal][1] = pos
                elif isinstance(op, Exercise):
                    if any(t.digest == op.digest and t.test_id == op.test_id for t in choices):
                        state["items"][op.ordinal][1] = pos
                elif op.aria_digest and op.ordinal is not None and op in offered:
                    state["items"][op.ordinal][1] = pos
        if self.plan.discover:
            possible = await page.evaluate("""()=>Array.from(document.links).slice(0,500)
                .filter(a=>a.origin===location.origin && !a.search && !a.hash && !a.username &&
                   !a.password && !a.hasAttribute('download') &&
                   a.href===location.origin+a.pathname)
                .map(a=>a.pathname.slice(0,161))""")
            paths = list(
                dict.fromkeys(
                    v
                    for v in possible
                    if isinstance(v, str)
                    and len(v) <= 160
                    and ROUTE.fullmatch(v)
                    and v not in self.plan.pages
                    and v not in self.plan.assets
                )
            )
            if self.plan.session:
                scoped = [v for v in paths if v in self.plan.session.routes]
                self.info["outside_role_count"] = len(paths) - len(scoped)
                paths = scoped
            self.info["suggested_pages"] = paths[: 127 if self.plan.explore else 15]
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
                    observation = await page.evaluate(
                        """async selector=>{
                        const controls=Array.from(document.querySelectorAll(selector)).slice(0,500);
                        const r=await axe.run({elementRef:true,runOnly:{type:'rule',values:[
                        'color-contrast','label','button-name','image-alt']}});
                        const current=document.querySelectorAll(selector);
                        const missing=new Set((r.violations.find(v=>v.id==='label')?.nodes||[])
                            .map(n=>n.element));
                        const label_controls=controls.flatMap((el,i)=>
                            el===current[i] && missing.has(el) ? [i] : []);
                        const positions = new Map(), targets = [];
                        for (const tag of ['input','select','textarea','button','img','a']) {
                            const elements = document.querySelectorAll(
                                tag === 'input' ? 'input:not([type=hidden])' : tag);
                            for (let i=0; i<Math.min(elements.length,500); i++)
                                positions.set(elements[i], {tag, ordinal:i});
                        }
                        for (const violation of r.violations) {
                            for (const node of violation.nodes) {
                                if (targets.length === 12) break;
                                const position = positions.get(node.element);
                                if (position) targets.push({rule:violation.id, ...position});
                            }
                        }
                        return {targets,label_controls,
                                violations:r.violations.map(v=>[v.id,v.nodes.length]),
                                incomplete:r.incomplete.length}
                    }""",
                        SELECTOR,
                    )
                    self.info["axe"] = AccessibilityObservation.model_validate(
                        observation
                    ).model_dump(mode="json")
                    if self.info["axe"]["incomplete"]:
                        self.gaps.append("axe_incomplete")
                    if self.plan.label_guard is not None:
                        linked = self.info["axe"]["label_controls"]
                        if (operations[0].ordinal in linked) != self.plan.label_guard:
                            self.gaps.append("label_observation_changed")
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
            second = await shot()
            stable = first == second
            if rules:
                after = await snapshot(page, rules, False)
                if after.get("hash") != self.initial or after.get("found") != snap["found"]:
                    self.gaps.append("dynamic_text_unstable")
                    return
                changes = 0 if stable else approved_pixel_changes(first, second, snap["found"])
                stable = changes >= 0
                if stable:
                    self.info["dynamic_pixels"] = changes
            if stable:
                self.image = first
                self.info["visual_hints_v1"] = [
                    [kind, cell]
                    for kind, cell in hints[:12]
                    if kind in ("clipping", "overlap")
                    and cell in ("NW", "N", "NE", "W", "C", "E", "SW", "S", "SE")
                ]
            else:
                self.gaps.append("unstable_pixels")
        if self.stage and operations:
            self.stage("controls")
        checks: list[Record] = []
        self.info["checks"] = checks
        # Keep the read-only inventory for replay even when a changed view blocks the gesture.
        if "view_changed" in self.gaps:
            return
        if self.session and self.session.failure:
            return
        if interactive:
            self.interacting = True
            if not self.plan.landing:
                await page.context.set_offline(True)
            caption_changed = False
            trial = self.plan.field_trial
            if trial and trial.caption_sha:
                idx = trial.hint.ordinal
                caption_changed = (
                    caption_digest((await captions(page, [idx]))[idx]) != trial.caption_sha
                )
            if self.plan.guard and (
                caption_changed
                or self.plan.view_guard
                and (await measure_view(page, icons)).signature() != self.plan.view_guard
                or self.gaps
                or self.interrupted
                or self.plan.field_trial
                and self.plan.field_trial.hint.model_dump(exclude_none=True)
                not in self.info.get("field_hints_v1", [])
                or self.info["surface"]["state"] != self.plan.guard
                or (await capture(page, SELECTOR)).state != self.plan.guard
            ):
                self.gaps.append("control_changed")
                return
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
                if op.kind == "icon_menu":
                    if not any(
                        m["index"] == op.ordinal and m["digest"] == op.digest for m in icons
                    ):
                        self.gaps.append("control_changed")
                        break
                elif op.ordinal >= len(state["items"]) or state["items"][op.ordinal][1] != i:
                    self.gaps.append("control_changed")
                    break
                try:
                    if self.plan.explore:
                        action["before"] = (await capture(page, SELECTOR)).state
                    if self.plan.chain is not None:
                        reason = await follow_path(page, self, op, action, self.plan.chain)
                    elif op.kind in KINDS:
                        reason = await gesture(page, op, action, self)
                    else:
                        reason = await exercise(
                            page,
                            op,
                            action,
                            lambda: self.interrupted,
                            explore=bool(self.plan.explore),
                            field_trial=self.plan.field_trial,
                        )
                    await asyncio.sleep(0.15)
                    if self.plan.explore:
                        action["after"] = (await capture(page, SELECTOR)).state
                        if (
                            self.plan.view_guard
                            and (await measure_view(page, icons)).signature()
                            != self.plan.view_guard
                        ):
                            action["result"] = "UNTESTED"
                            reason = "view_not_restored"
                        if (
                            isinstance(op, CommandExercise)
                            and action["result"] == "PASS"
                            and (
                                action["after"] != action["observed"]
                                or action["before"] == action["observed"]
                            )
                        ):
                            action["result"] = "UNTESTED"
                            reason = "command_unstable"
                        if op.kind == "button":
                            action["observed"] = action["after"]
                    if (
                        op.kind == "link"
                        and self.plan.landing
                        and (
                            page.url != self.plan.origin + self.plan.landing.path
                            or action.get("after") != action.get("observed")
                        )
                    ):
                        action["result"] = "UNTESTED"
                        self.gaps.append("landing_unstable")
                        break
                    if self.interrupted:
                        action["result"] = "UNTESTED"
                        self.gaps.append("interaction_incomplete")
                        break
                    if reason:
                        self.gaps.append(reason)
                        break
                except Exception as exc:
                    # Browser exception messages can contain URLs, selectors and page text.
                    # Preserve a bounded category and the last observed step, never the message.
                    from playwright.async_api import Error as BrowserError
                    from playwright.async_api import TimeoutError as BrowserTimeout

                    action["interruption"] = dict(
                        category=(
                            "timeout"
                            if isinstance(exc, (BrowserTimeout, TimeoutError))
                            else "browser"
                            if isinstance(exc, BrowserError)
                            else "driver"
                        ),
                        depth=len(action.get("trail", [])),
                        phase=(
                            "after_gesture"
                            if action["executed"]
                            else "awaiting_gesture"
                            if "expected" in action
                            else "before_gesture"
                        ),
                    )
                    if action["result"] == "PASS":
                        action["result"] = "UNTESTED"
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
                if self.plan.explore:
                    check["before"] = (await capture(page, SELECTOR)).state
                await summary.click(timeout=1200)
                check["executed"] = True
                if op.aria_digest:
                    await asyncio.sleep(0.15)
                    opened = await element.get_attribute("aria-expanded", timeout=500) == "true"
                else:
                    opened = await element.get_attribute("open", timeout=500) is not None
                check["opened"] = opened
                if opened:
                    if self.plan.explore:
                        check["observed"] = (await capture(page, SELECTOR)).state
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
                if self.plan.explore:
                    check["after"] = (await capture(page, SELECTOR)).state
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
    session: RoleSession | None = None,
    form_captions: dict[str, dict[int, dict[str, str]]] | None = None,
) -> Record:
    if bool(session) != bool(plan.session):
        raise ValueError("Missing isolated session")
    width, height = SIZES[view]
    queue = deque([(0, 0)])
    seen = {0}
    rows: list[Record] = []
    edges = []
    # Preserve completed observations and mark the remaining scope on budget exhaustion.
    deadline = asyncio.get_running_loop().time() + 540
    while queue and len(rows) < plan.max_pages and not (session and session.failure):
        if plan.explore and asyncio.get_running_loop().time() >= deadline:
            break
        index, depth = queue.popleft()
        path = plan.pages[index]
        key = f"{profile}-p{index}"
        probe = Probe(plan, path, mock, axe)
        probe.label_hints = label_hints
        probe.captions = form_captions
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
            target.session = session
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
        if probe.interacting and not (session and session.failure):
            recheck = Probe(plan, path, mock, None)
            recheck.rechecking = True
            verification = await visit(recheck)
            recovery = dict(
                loaded=not verification["gaps"]
                and verification["navigation"] == "loaded"
                and not recheck.gaps,
                snapshot=probe.initial is not None and recheck.initial == probe.initial,
                surface=not plan.explore
                or recheck.info.get("surface") == probe.info.get("surface"),
            )
            recovered = all(recovery.values())
            if plan.explore and not recovered:
                probe.info["recovery_mismatch"] = [k for k, ok in recovery.items() if not ok]
            probe.info["fresh_state"] = recovered
            if plan.guard and recovered:
                probe.info["fresh_candidates"] = recheck.info.get("fresh_candidates", [])
            checks = probe.info.get("checks", [])
            for check in checks:
                if check["kind"] == "link" and plan.landing:
                    check["landed_state"] = check.pop("after", None)
                    check["after"] = recheck.info.get("surface", {}).get("state")
                    if (
                        not recovered
                        or probe.interrupted
                        or check.get("before") != check.get("after")
                        or plan.toggles[0].ordinal is None
                        or not isinstance(plan.toggles[0], Exercise)
                        or plan.toggles[0].digest not in probe.info.get("fresh_candidates", [])
                    ):
                        check["result"] = "UNTESTED"
                        probe.gaps.append("unverified_landing")
                if check["result"] == "PASS" and check["kind"] in KINDS:
                    action = plan.toggles[0]
                    if (
                        not isinstance(action, Exercise)
                        or action.digest not in probe.info.get("fresh_candidates", [])
                        or not confirmed_effect(check, plan.landing, plan.cycles, action)
                    ):
                        check["result"] = "UNTESTED"
                        probe.gaps.append("unverified_effect")
                if check.get("expected", {}).get("state") == "command":
                    # An intentional new field remains until the independent reload.
                    check["settled"] = check.pop("after", None)
                    check["after"] = recheck.info.get("surface", {}).get("state")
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
        if session and session.failure:
            probe.gaps.append(session.failure)
            for action in probe.info.get("checks", []):
                if action["result"] == "PASS":
                    action["result"] = "UNTESTED"
        if plan.explore and result["navigation"] != "loaded":
            for check in probe.info.get("checks", []):
                if check["result"] == "PASS":
                    check["result"] = "UNTESTED"
        if plan.discover:
            probe.info["suggested_assets"] = sorted(probe.resources)
            if plan.explore and probe.static:
                probe.info["static_candidates"] = probe.static
        if plan.explore:
            if "surface" not in probe.info:
                probe.gaps.append("missing_surface")
            for check in probe.info.get("checks", []):
                if check["result"] == "PASS" and (
                    not all(check.get(k) for k in ("before", "observed", "after"))
                    or (check["kind"] != "button" and check["before"] != check["after"])
                ):
                    check["result"] = "UNTESTED"
                    probe.gaps.append("state_mismatch")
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
        **({"explore": plan.explore} if plan.explore else {}),
        **({"session": session.evidence()} if session else {}),
        "profile": profile,
        "engine_version": browser.version,
        "os": platform.platform(),
        "viewport": [width, height],
        "nodes": rows,
        "edges": edges,
        "unreached": sorted(set(range(len(plan.pages))) - {row["page"] for row in rows}),
    }


async def run_tour(
    plan: Tour,
    mock: dict[str, str] | None = None,
    progress: Callable[[Record], None] | None = None,
    *,
    label_hints: dict[str, str] | None = None,
    chromium_path: str | None = None,
    allow_session: bool = False,
    form_captions: dict[str, dict[int, dict[str, str]]] | None = None,
) -> tuple[list[Record], dict[str, bytes]]:
    from playwright.async_api import async_playwright

    if form_captions is not None and (
        plan.session or plan.toggles or not plan.explore or not plan.discover
    ):
        raise ValueError("Only collect captions in a read-only local discovery")
    if plan.session and (not allow_session or mock is not None or label_hints is not None):
        raise ValueError("Role sessions require explicit local approval")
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
                        client = None
                        try:
                            if not browser:
                                browser = await getattr(pw, name).launch(
                                    headless=True,
                                    timeout=15000,
                                    executable_path=chromium_path if name == "chromium" else None,
                                )
                            session = None
                            if plan.session:
                                client = await pw.request.new_context()
                                session = RoleSession(plan.origin, plan.session, client)
                                await session.open()
                            async with asyncio.timeout(600 if plan.explore else 90):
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
                                        session,
                                        form_captions,
                                    )
                                )
                        except Exception as exc:
                            runs.append(
                                {
                                    **({"explore": plan.explore} if plan.explore else {}),
                                    "profile": profile,
                                    "unavailable": type(exc).__name__,
                                    "nodes": [],
                                    "edges": [],
                                    "unreached": list(range(len(plan.pages))),
                                }
                            )
                        finally:
                            if client is not None:
                                await client.dispose()
            finally:
                if browser:
                    await browser.close()
    return runs, images
