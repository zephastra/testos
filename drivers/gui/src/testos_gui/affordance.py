"""Anonymous control semantics and narrowly scoped, observable browser gestures."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .exercises import SELECTOR, Exercise
from .menu_probe import confirmed_menu, probe_menu
from .surface import EXPOSURE_BARRIER, capture

Row = dict[str, Any]
KINDS = {
    "link",
    "fragment",
    "panel",
    "dialog_open",
    "pressed",
    "multi",
    "cycle",
    "nav_toggle",
    "icon_menu",
}


class Landing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    path: str
    state: str = Field(pattern="^[a-f0-9]{64}$")


class Cycle(BaseModel):
    """An operator's public presentation-state example. No arbitrary selector or script."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    path: str
    ordinal: int = Field(ge=0, le=499)
    element: Literal["html", "body"]
    attribute: str = Field(pattern=r"^data-[a-z][a-z0-9-]{0,30}$")
    values: list[str] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        import re

        if len(set(self.values)) != len(self.values) or any(
            not re.fullmatch("[a-zA-Z0-9_-]{1,24}", v) for v in self.values
        ):
            raise ValueError("Expected distinct public presentation states")
        return self


def confirmed_effect(
    check: Row, landing: Landing | None, cycles: list[Cycle], op: Exercise
) -> bool:
    """Require the same observations at capture and when reading a successful gesture."""
    effect = check.get("actual")
    if (
        not isinstance(effect, dict)
        or type(effect.get("completed")) is not int
        or effect["completed"] != 1
    ):
        return False
    if op.kind == "link":
        return (
            landing is not None
            and effect.get("landed") is True
            and effect.get("matched") is True
            and check.get("observed") == check.get("landed_state") == landing.state
        )
    if effect.get("restored") is not True:
        return False
    if op.kind == "icon_menu":
        return confirmed_menu(effect)
    if op.kind == "fragment":
        return effect.get("matched") is True
    if op.kind == "nav_toggle":
        return all(
            effect.get(key) is True
            for key in ("changed", "collapsed", "visible_again", "same_pair")
        )
    if op.kind == "cycle":
        rule = next((r for r in cycles if r.path == op.path and r.ordinal == op.ordinal), None)
        states = effect.get("states")
        if (
            not rule
            or not isinstance(states, list)
            or len(states) != len(rule.values)
            or not all(v is True for v in states)
        ):
            return False
    return op.kind in KINDS and effect.get("changed") is True


# Only for separately opted-in local path reviews. A shared ID token alone is not a relation.
# No customer text, identifier vocabulary, class names or URLs are interpreted here.
NAV_PAIR = r"""(e,closed)=>{
 const nav=e.nextElementSibling;
 if(e.localName!=='button'||!nav?.matches('nav,[role=navigation]')||
    e.form||e.closest('form,a,label,[data-private]')||
    e.matches('[form],[formaction],[formmethod],[command],[commandfor],[onclick],[popovertarget],'+
              '[aria-pressed],[aria-haspopup],[name],[value],[role]:not([role=button])')||
    (e.hasAttribute('type')&&e.type!=='button')||!e.getAttribute('aria-label')?.trim()||
    nav.closest('[data-private],[inert]')||!nav.id||!nav.querySelector('a[href]')||
    nav.getAttribute('aria-expanded')!==String(!closed)||
    e.hasAttribute('aria-expanded')&&e.getAttribute('aria-expanded')!==String(!closed))
    return null;
 const unique=x=>!!x.id&&document.querySelectorAll('#'+CSS.escape(x.id)).length===1;
 if(!unique(nav))return null;
 if(e.hasAttribute('aria-controls')){
   if(e.getAttribute('aria-controls')!==nav.id)return null;
 }else if(!unique(e)||nav.id.length<3||!['-','_',':'].some(sep=>e.id.endsWith(sep+nav.id))||
          e.textContent.trim()||e.children.length)return null;
 const barrier=(__barrier__)(nav);
 if(!closed)return !barrier&&!nav.closest('[hidden],[aria-hidden=true]')?nav:null;
 return ['css_visibility','display_none','empty_box','ancestor_clip'].includes(barrier)?nav:null;
}""".replace("__barrier__", EXPOSURE_BARRIER)


# Return classifications and digests only. Each target is resolved again on the same
# element handle before activation. Never pass an href, page label or input value out.
CLASSIFY = r"""async (e,{i,rule,pairs=false,closed=false})=>{
 const tag=e.localName, role=e.getAttribute('role'), type=e.type;
 const skip=(reason,barrier)=>barrier?{reason,barrier}:{reason};
 if(e.matches(':disabled'))return skip('disabled',e.hasAttribute('disabled')?
     'native_disabled':'inherited_disabled');
 if(e.closest('[inert]'))return skip('disabled','inert');
 if(e.closest('[aria-disabled=true]'))return skip('disabled','aria_disabled');
 if(e.closest('[contenteditable],[data-private]')||
   /password|token|otp|secret|credit.card|cc-|one-time|transaction|webauthn/i.test(
    [type,e.id,e.name,e.autocomplete].join(' ')))return skip('private');
 if(e.closest('[hidden]'))return skip('hidden',e.hidden?'hidden_attribute':'parent_hidden');
 if(e.closest('[aria-hidden=true]'))return skip('hidden','aria_hidden');
 const barrier=(__barrier__)(e);
 if(barrier)return skip('hidden',barrier);
 const controls=e.getAttribute('aria-controls'), popup=e.getAttribute('popovertarget');
 const target=document.getElementById(controls||popup||'');
 const visible=x=>x&&x.getClientRects().length&&getComputedStyle(x).visibility==='visible';
 let kind,extra;
 if(tag==='a'){
   const dest=e.href;
   if(e.hasAttribute('download')||e.hasAttribute('ping')||e.hasAttribute('attributionsrc')||
      (e.target&&e.target!=='_self')||document.querySelector('base[target]')||
      e.hasAttribute('onclick')||e.closest('form')||role&&role!=='link')return skip('link_effect');
   if(e.origin!==location.origin||e.username||e.password)return skip('external');
   if(e.search||dest.includes('?'))return skip('query');
   if(e.hash){
     if(dest.split('#')[0]!==location.href||!/^#[a-zA-Z0-9_-]{1,100}$/.test(e.hash)||
         !document.getElementById(e.hash.slice(1)))return skip('unknown_target');
     kind='fragment';
   }else if(dest===location.origin+e.pathname)kind='link';
   else return skip('unknown_target');
   extra=dest;
 }else if(tag==='button'||(tag==='input'&&['reset','submit','image'].includes(type))){
   if(e.form||e.closest('form')||e.hasAttribute('form')||e.hasAttribute('formaction')||
       e.hasAttribute('commandfor')||type==='reset'||tag==='input')return skip('form_action');
   if(rule&&rule.values[0]===document.querySelector(rule.element)?.getAttribute(rule.attribute)){
     kind='cycle';extra=rule;
   }else if(!closed&&type==='button'&&target&&!visible(target)&&
         !target.closest('[data-private]')&&(!popup||popup===target.id)&&
         (!controls||controls===target.id)){
     if(target.localName==='dialog'||target.getAttribute('role')==='dialog')kind='dialog_open';
     else if(e.getAttribute('aria-expanded')==='false'||(popup&&target.hasAttribute('popover')))
        kind='panel';
     else return skip('button_unreviewed','unknown_transition');
     extra=[target.id,target.localName,target.getAttribute('role'),popup];
   }else if(type==='button'&&!controls&&!popup&&
           ['true','false'].includes(e.getAttribute('aria-pressed'))){
     kind='pressed';extra=e.getAttribute('aria-pressed');
   }else{
     const nav=pairs&&(__pair__)(e,closed);
     if(!nav)return skip('button_unreviewed',controls||popup?
       'unverified_target':'missing_expected_state');
     kind='nav_toggle';
     extra=[nav.localName,nav.id,nav.getAttribute('role'),nav.getAttribute('aria-label')];
   }
 }else if(tag==='summary'&&e.parentElement.localName==='details'&&!e.parentElement.open&&
        !e.parentElement.hasAttribute('name')&&!e.querySelector('a,button,input,select')){
    kind='panel';extra=e.parentElement.id;
 }else if(tag==='select'&&e.multiple){
    const options=Array.from(e.options);
    if(options.length>100||!options.some(o=>!o.selected&&!o.matches(':disabled'))||
       options.some(o=>o.selected&&o.matches(':disabled')))return skip('no_option');
    kind='multi'; extra=options.map(o=>[o.disabled,o.selected,o.value]);
 }else return skip('no_safe_check');
 const identity=[i,tag,type,role,e.id,e.name,kind,extra,e.getAttribute('aria-label'),
    e.textContent.slice(0,256),e.dataset.testid,controls];
 const bytes=new TextEncoder().encode(JSON.stringify(identity));
 const hash=await crypto.subtle.digest('SHA-256',bytes);
 return {kind,digest:Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')};
}""".replace("__barrier__", EXPOSURE_BARRIER).replace("__pair__", NAV_PAIR)


# Optional, local discovery only. Group by actual blocking element, never by proximity,
# wording or CSS class. Shared containers and ARIA declarations aren't proof of an effect.
_CONDITIONS = r"""(all,hints)=>{
 const privateControl=e=>e.closest('[data-private],[contenteditable]')||
   /password|token|otp|secret|credit.card|cc-|one-time|transaction|webauthn/i.test(
     [e.type,e.id,e.name,e.autocomplete].join(' '));
 const blockedBy=(e,barrier)=>{
   if(barrier==='closed_dialog')return e.closest('dialog:not([open])');
   if(barrier==='closed_details')return e.closest('details:not([open])');
   if(barrier==='parent_hidden')return e.closest('[hidden]');
   if(barrier==='aria_hidden')return e.closest('[aria-hidden=true]');
   if(barrier==='inert')return e.closest('[inert]');
   if(barrier==='aria_disabled')return e.closest('[aria-disabled=true]');
   if(barrier==='inherited_disabled')return e.closest('fieldset[disabled]');
   if(barrier==='parent_display_none'){
     for(let p=e.parentElement;p;p=p.parentElement)
       if(getComputedStyle(p).display==='none')return p;
   }
   return null;
 };
 const ids=new Map(), groups=new Map(), declarations=new Map();
 for(const e of document.querySelectorAll('[id]'))if(e.id)ids.set(e.id,ids.has(e.id)?null:e);
 for(const [i,e] of all.entries()){
   if(privateControl(e)||['hidden','disabled','private'].includes(hints[i].reason))continue;
   const targets=new Set();
   if(e.localName==='summary'&&e.parentElement?.localName==='details'&&
      e.parentElement.querySelector(':scope > summary')===e)targets.add(e.parentElement);
   for(const name of ['aria-controls','popovertarget','commandfor']){
     const id=e.getAttribute(name);
     if(id&&ids.get(id))targets.add(ids.get(id));
   }
   for(const t of targets){
     if(!declarations.has(t))declarations.set(t,[]);
     declarations.get(t).push(i);
   }
 }
 for(const [i,e] of all.entries()){
   const h=hints[i];
   if(!['hidden','disabled'].includes(h.reason)||privateControl(e))continue;
   const parent=blockedBy(e,h.barrier);
   const command=e.localName==='button'||(e.localName==='input'&&
     ['submit','button','reset','image'].includes(e.type));
   const info={form_command:!!(command&&(e.form||e.closest('form')||
     e.hasAttribute('form')||e.hasAttribute('formaction')))};
   if(parent&&parent!==e){
     if(!groups.has(parent))groups.set(parent,groups.size);
     info.group=groups.get(parent);
   }
   const controls=declarations.get(parent||e);
   if(controls&&controls.length<=8)info.controllers=controls.filter(n=>n!==i);
   if(info.form_command&&e.form)info.empty_lists=all.filter(x=>x.localName==='select'&&
     x.form===e.form&&!privateControl(x)&&x.options.length===0).length;
   h.context=info;
 }
}"""


async def classify(
    page: Any, rules: list[Cycle], *, navigation_pairs: bool = False, control_context: bool = False
) -> list[Row]:
    value: list[Row] = await page.evaluate(
        """async ([selector,rules,pairs,context])=>{
        const all=Array.from(document.querySelectorAll(selector)).slice(0,500);
        const hints=await Promise.all(all.map((e,i)=>
          (CLASSIFY)(e,{i,pairs,rule:rules.find(r=>r.ordinal===i)})));
        if(context){
          const current=Array.from(document.querySelectorAll(selector)).slice(0,500);
          if(all.length!==current.length||all.some((e,i)=>e!==current[i]))
            throw Error('Control inventory changed');
          (CONDITIONS)(all,hints);
        }
        return hints;
        }""".replace("CLASSIFY", CLASSIFY).replace("CONDITIONS", _CONDITIONS),
        [SELECTOR, [r.model_dump() for r in rules], navigation_pairs, control_context],
    )
    return value


async def gesture(
    page: Any,
    op: Exercise,
    check: Row,
    probe: Any,
    *,
    during: Callable[[], Awaitable[None]] | None = None,
) -> str | None:
    if op.kind == "icon_menu":
        if not during or not probe.plan.icon_menus:
            return "control_changed"
        return await probe_menu(page, op, check, probe, during)
    el = await page.locator(SELECTOR).nth(op.ordinal).element_handle(timeout=800)
    rule = next(
        (r for r in probe.plan.cycles if r.ordinal == op.ordinal and r.path == op.path), None
    )
    params = dict(
        i=op.ordinal, rule=rule.model_dump() if rule else None, pairs=op.kind == "nav_toggle"
    )
    identity = await el.evaluate(CLASSIFY, params)
    if identity != {"kind": op.kind, "digest": op.digest}:
        return "control_changed"
    actual: Row = {"completed": 0}
    check.update(expected=dict(state="restore", repeat=1, cents=None), actual=actual)

    async def sample() -> None:
        check["observed"] = (await capture(page, SELECTOR)).state

    if op.kind == "link":
        dest = probe.plan.landing
        url = probe.plan.origin + dest.path
        if await el.evaluate("e=>e.href") != url:
            return "control_changed"
        probe.armed = True
        try:
            await el.click(timeout=1800)
            check["executed"] = True
            await page.wait_for_load_state("load", timeout=3000)
            await asyncio.sleep(0.3)
            await sample()
            actual["landed"] = probe.landed and page.url == url
            actual["matched"] = check["observed"] == dest.state
        finally:
            probe.armed = False
        if not actual["landed"]:
            return "navigation_unconfirmed"
        # Restoration is measured by the independent reload in traverse.
    elif op.kind == "fragment":
        await el.focus()
        await el.press("Enter", timeout=900)
        check["executed"] = True
        await asyncio.sleep(0.2)
        actual["matched"] = await el.evaluate("""e=>{
          const t=document.querySelector(':target');
          return location.href===e.href&&!!t&&t.id===e.hash.slice(1)&&
           (t===document.activeElement||t.getBoundingClientRect().top<innerHeight&&
            t.getBoundingClientRect().bottom>0)
        }""")
        await sample()
        if actual["matched"] and not probe.interrupted:
            await page.go_back(timeout=1200)
        actual["restored"] = page.url == probe.plan.origin + op.path
    elif op.kind == "multi":
        initial = await el.evaluate("e=>Array.from(e.options,o=>o.selected)")
        target = await el.evaluate(
            "e=>Array.from(e.options).findIndex(o=>!o.selected&&!o.matches(':disabled'))"
        )
        chosen = [i for i, v in enumerate(initial) if v]
        await el.select_option(index=sorted([*chosen, target]), timeout=900)
        check["executed"] = True
        await sample()
        actual["changed"] = await el.evaluate("e=>Array.from(e.options,o=>o.selected)") == [
            v or i == target for i, v in enumerate(initial)
        ]
        if probe.interrupted:
            return "interaction_incomplete"
        if during and actual["changed"]:
            await during()
            if probe.interrupted:
                return "interaction_incomplete"
        await el.select_option(index=chosen, timeout=900)
        actual["restored"] = await el.evaluate("e=>Array.from(e.options,o=>o.selected)") == initial
    elif op.kind == "nav_toggle":
        nav = await el.evaluate_handle("e=>e.nextElementSibling")

        async def matches(closed: bool) -> bool:
            return (
                not probe.interrupted
                and await el.evaluate(" (e,n)=>e.isConnected&&e.nextElementSibling===n", nav)
                and await el.evaluate(CLASSIFY, dict(params, closed=closed)) == identity
            )

        if not await matches(False):
            return "control_changed"
        await el.click(timeout=1000)
        check["executed"] = True
        await asyncio.sleep(0.25)
        await sample()
        actual["collapsed"] = actual["changed"] = await matches(True)
        if actual["collapsed"]:
            if during:
                await during()
            if not await matches(True):
                return "control_changed"
            await el.click(timeout=1000)
            await asyncio.sleep(0.25)
        actual["same_pair"] = await el.evaluate(" (e,n)=>e.nextElementSibling===n", nav)
        actual["visible_again"] = actual["restored"] = await matches(False)
        await nav.dispose()
    elif op.kind == "cycle":
        if not rule:
            return "precondition"
        root = page.locator(rule.element)
        actual["states"] = []
        for value in [*rule.values[1:], rule.values[0]]:
            if probe.interrupted:
                return "interaction_incomplete"
            await el.click(timeout=900)
            check["executed"] = True
            await asyncio.sleep(0.12)
            actual["states"].append(await root.get_attribute(rule.attribute, timeout=600) == value)
            await sample()
            if not actual["states"][-1]:
                break
        actual["changed"] = all(actual["states"]) and len(actual["states"]) == len(rule.values)
        actual["restored"] = await root.get_attribute(rule.attribute, timeout=600) == rule.values[0]
    else:
        # Verify the associated visible panel as well as the button flag.
        panel = await el.evaluate_handle("""e=>e.localName==='summary'?e.parentElement:
            document.getElementById(e.getAttribute('aria-controls')||
                                    e.getAttribute('popovertarget')||'')""")
        original = await el.get_attribute("aria-pressed")
        expanded = await el.get_attribute("aria-expanded")
        state = """([e,p,initial,expanded,on])=>{
           if(!e.isConnected)return false;
           if(initial!==null&&!p)return e.getAttribute('aria-pressed')===(on?
             (initial==='true'?'false':'true'):initial);
           if(!p?.isConnected)return false;
           if(e.localName==='summary')return p.open===on;
           const shown=!!p.getClientRects().length&&getComputedStyle(p).visibility==='visible';
           return shown===on&&(expanded===null||e.getAttribute('aria-expanded')===String(on));
        }"""
        await el.click(timeout=900)
        check["executed"] = True
        await asyncio.sleep(0.25)
        await sample()
        actual["changed"] = await page.evaluate(state, [el, panel, original, expanded, True])
        if probe.interrupted:
            return "interaction_incomplete"
        if actual["changed"]:
            if during:
                await during()
                if probe.interrupted:
                    return "interaction_incomplete"
            if op.kind == "dialog_open":
                await page.keyboard.press("Escape")
            else:
                await el.click(timeout=900)
            await asyncio.sleep(0.25)
        actual["restored"] = await page.evaluate(state, [el, panel, original, expanded, False])
    actual["completed"] = 1
    check["result"] = "PASS" if all(actual.values()) else "FAIL"
    return "restore_failed" if actual.get("restored") is False else None
