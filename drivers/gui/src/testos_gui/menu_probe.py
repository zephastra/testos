"""Optional presentation-only probes for standalone column icons in isolated copies."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from .exercises import SELECTOR, Exercise
from .surface import EXPOSED

Row = dict[str, Any]

# Keep real element references in the page. Never return markup, destinations or field values.
# A pointer cursor is only a candidate. Require a separate plan approval and a measured effect.
_SCAN = """async selector=>{
 const controls=Array.from(document.querySelectorAll(selector));
 const icons=Array.from(document.querySelectorAll('svg'));
 const groups=new Map(), visible=EXPOSED;
 if(controls.length>500||icons.length>100)return [];
 for(const [index,link] of controls.entries()){
   if(link.localName!=='a'||link.closest('form,[data-private],[contenteditable],[inert]')||
      /password|token|otp|secret|credit.card|cc-|one-time|transaction|webauthn/i.test(
        [link.id,link.name].join(' ')))continue;
   let box=link.parentElement;
   while(box&&getComputedStyle(box).display!=='none')box=box.parentElement;
   if(!box||box===document.body||box.querySelector(
     'input,textarea,select,button,form,[data-private],[contenteditable],iframe'))continue;
   if(!groups.has(box))groups.set(box,[]);
   groups.get(box).push({index,link});
 }
 const choices=[...groups.entries()].filter(([,links])=>links.length>=2&&links.length<=30);
 if(choices.length!==1)return [];
 const [box,links]=choices[0], candidates=[];
 // Keep references and public state flags inside this browsing context. Never read input text.
 const flags=()=>JSON.stringify(controls.map(e=>[e.checked,e.selectedIndex,
    e.options&&Array.from(e.options,o=>o.selected),e.matches(':disabled'),
    e.getAttribute('aria-disabled'),e.getAttribute('aria-pressed'),
    e.getAttribute('aria-selected'),e.getAttribute('aria-expanded')]));
 const before=flags();
 for(const [index,icon] of icons.entries()){
   const header=icon.closest('th,[role=columnheader]');
   if(!header||icon.parentElement?.closest('svg')||
      icon.closest('form,button,a,label,summary,[onclick],[inert],[aria-disabled=true],'+
        '[contenteditable],[hidden],[aria-hidden=true],[data-private],[role=button]')||
      icon.querySelector('a,script,foreignObject,[onclick],[data-private]')||
      header.querySelector('input,textarea,select,[data-private]')||
      getComputedStyle(icon).cursor!=='pointer'||!visible(icon))continue;
   const key=JSON.stringify([index,header.outerHTML,box.outerHTML,links.map(x=>x.index)]);
   if(key.length>65536)continue;
   const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(key));
   const digest=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('');
   candidates.push({index,digest,icon,box,links,body:document.body,controls,flags,before});
 }
 return candidates.length<=12?candidates:[];
}""".replace("EXPOSED", EXPOSED)

_VISIBLE = """({icon,index,links,box,body,controls,flags,before},selector)=>{
 const all=document.querySelectorAll(selector),visible=EXPOSED;
 if(document.body!==body||document.querySelectorAll('svg')[index]!==icon||!box.isConnected||
    flags()!==before||all.length!==controls.length||controls.some((e,i)=>all[i]!==e)||
    links.some(x=>all[x.index]!==x.link||!box.contains(x.link)))return null;
 const shown=links.filter(x=>visible(x.link)&&
   !x.link.closest('[aria-hidden=true],[hidden],[inert],[data-private]')).map(x=>x.index);
 return shown.length||getComputedStyle(box).display==='none'?shown:null;
}""".replace("EXPOSED", EXPOSED)


async def discover_icons(page: Any) -> list[Row]:
    items = await page.evaluate_handle(_SCAN, SELECTOR)
    try:
        rows: list[Row] = await items.evaluate(
            "items=>items.map(({index,digest,links})=>({index,digest,links:links.map(x=>x.index)}))"
        )
        return rows
    finally:
        await items.dispose()


def confirmed_menu(actual: Row) -> bool:
    links = actual.get("visible_links")
    return (
        actual.get("changed") is True
        and actual.get("dismissed") is True
        and isinstance(links, list)
        and 1 <= len(links) <= 30
        and all(type(i) is int and 0 <= i < 500 for i in links)
        and links == sorted(set(links))
    )


async def probe_menu(
    page: Any, op: Exercise, check: Row, probe: Any, during: Callable[[], Awaitable[None]]
) -> str | None:
    items = await page.evaluate_handle(_SCAN, SELECTOR)
    try:
        candidate = await items.evaluate_handle(
            "(rows,[i,d])=>rows.find(x=>x.index===i&&x.digest===d)", [op.ordinal, op.digest]
        )
        if (
            not await candidate.evaluate("x=>!!x")
            or await candidate.evaluate(_VISIBLE, SELECTOR) != []
        ):
            return "control_changed"
        handle = await candidate.get_property("icon")
        icon = handle.as_element()
        if not icon or probe.interrupted:
            return "control_changed"
        actual: Row = dict(completed=0)
        check.update(expected=dict(state="restore", repeat=1, cents=None), actual=actual)
        await icon.click(timeout=1200)
        check["executed"] = True
        await asyncio.sleep(0.25)
        shown = await candidate.evaluate(_VISIBLE, SELECTOR)
        if not shown or probe.interrupted:
            return "unconfirmed_menu"
        actual.update(visible_links=shown, changed=True)
        await during()
        if probe.interrupted or await candidate.evaluate(_VISIBLE, SELECTOR) != shown:
            return "unstable_menu"
        # Explicit body event, never a coordinate guess or a click on a menu entry.
        actual["dismissed"] = await candidate.evaluate("""({body})=>{
          if(body!==document.body||body.closest('[inert],[data-private]'))return false;
          HTMLElement.prototype.click.call(body);return true;
        }""")
        await asyncio.sleep(0.25)
        actual["restored"] = await candidate.evaluate(_VISIBLE, SELECTOR) == []
        actual["completed"] = 1
        if not actual["restored"] or not actual["dismissed"] or probe.interrupted:
            return "restore_failed"
        check["result"] = "PASS"
        return None
    finally:
        await items.dispose()
