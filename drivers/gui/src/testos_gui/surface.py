"""Local UI observation and bounded gestures on already approved controls."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from testos_contracts.ui_state import Surface

from .native_cases import format_cases, stepped_cases

EXTENDED = (
    "pattern",
    "stepped",
    "tab",
    "number",
    "length",
    "range",
    "radio",
    "date",
    "time",
    "hover",
    "scroll",
    "upload",
)
# Structure and flags, never user text or field contents. Active gestures are recorded separately.
SURFACE = """async selector=>{
 const hash=async v=>Array.from(new Uint8Array(await crypto.subtle.digest(
   'SHA-256',new TextEncoder().encode(JSON.stringify(v)))),
      n=>n.toString(16).padStart(2,'0')).join('');
 const shape=[], flags=[];
 let visible=0, disabled=0;
 for(const e of Array.from(document.querySelectorAll(selector)).slice(0,500)){
   const shown=e.getClientRects().length>0 && getComputedStyle(e).visibility==='visible';
   const off=e.matches(':disabled')||!!e.closest('[aria-disabled=true]');
   visible+=Number(shown);disabled+=Number(off);
   shape.push([e.localName,e.type,e.getAttribute('role'),e.required,e.minLength,e.maxLength,
     e.min,e.max,e.step,e.multiple,e.options?.length,!!e.form,e.dataset.testid,e.id,
     e.getAttribute('aria-controls')]);
   flags.push([shown,off,e.checked,e.selectedIndex,e.type==='range'?e.value:!!e.value,e.validity?.valid,
     e.getAttribute('aria-expanded'),e.getAttribute('aria-pressed'),
     e.getAttribute('aria-selected'),e.parentElement?.open]);
 }
 const structure=await hash(shape);
 return {structure,state:await hash([structure,flags]),controls:flags.length,visible,disabled};
}"""


async def capture(page: Any, selector: str) -> Surface:
    return Surface.model_validate(await page.evaluate(SURFACE, selector))


# Some rich editors expose a full-sized proxy input inside a zero-height clipping box.
# Do not discard ordinary fields merely because the page needs to scroll.
EXPOSURE_BARRIER = """e=>{
 const r=e.getBoundingClientRect();
 if(!r.width||!r.height){
   if(e.closest('dialog:not([open])'))return 'closed_dialog';
   for(let p=e;p;p=p.parentElement){
     if(getComputedStyle(p).display==='none')return p===e?'display_none':'parent_display_none';
   }
   return 'empty_box';
 }
 if(getComputedStyle(e).pointerEvents==='none')return 'pointer_events_none';
 let top=r.top,bottom=r.bottom,left=r.left,right=r.right;
 for(let p=e;p;p=p.parentElement){
   const s=getComputedStyle(p);
   if(+s.opacity===0)return 'transparent';
   if(s.visibility!=='visible'||s.contentVisibility==='hidden')return 'css_visibility';
   if(p===e)continue;
   // Chromium can give descendants a layout box inside closed native disclosures.
   if(p.localName==='details'&&!p.open&&!p.querySelector(':scope > summary')?.contains(e))
       return 'closed_details';
   const b=p.getBoundingClientRect();
   if(['clip','hidden'].includes(s.overflowY)){
      top=Math.max(top,b.top);bottom=Math.min(bottom,b.bottom);
   }
   if(['clip','hidden'].includes(s.overflowX)){
      left=Math.max(left,b.left);right=Math.min(right,b.right);
   }
   if(top>=bottom||left>=right)return 'ancestor_clip';
 }
 return null;
}"""
EXPOSED = f"e=>({EXPOSURE_BARRIER})(e)===null"

# Identity includes ordinal, constraints and local context. No supplied selector or value.
SPECIAL = r"""async (e,i)=>{
 if(!(__exposed__)(e))return null;
 const role=e.getAttribute('role');
 if(!e.getClientRects().length||e.matches(':disabled')||
    getComputedStyle(e).visibility!=='visible'||e.readOnly||
    e.closest('a,[contenteditable],[hidden],[data-private],[inert],[aria-hidden=true],'+
      '[aria-disabled=true]')||e.hasAttribute('formaction')||
    /password|token|otp|secret|credit.card|cc-|one-time|transaction|webauthn/i.test(
      [e.autocomplete,e.id,e.name].join(' ')))return null;
 let kind, extra;
 if(e.localName==='button'&&e.type==='button'&&!e.form&&
    e.hasAttribute('aria-describedby')&&!role){
   const id=e.getAttribute('aria-describedby'), t=document.getElementById(id);
   if(!t||t.getAttribute('role')!=='tooltip'||t.getClientRects().length||
      t.closest('[data-private]'))return null;
   kind='hover';extra=[id];
 }else if(e.localName==='textarea'&&e.scrollTop===0&&e.scrollHeight>e.clientHeight+8&&
          ['auto','scroll'].includes(getComputedStyle(e).overflowY)){
   kind='scroll';extra=[e.clientHeight,e.scrollHeight];
 }else if(e.localName==='input'&&e.type==='file'&&!e.multiple&&!e.files.length&&
          !e.webkitdirectory&&!e.hasAttribute('capture')&&
          (!e.accept||e.accept.split(',').some(a=>['.txt','text/plain'].includes(a.trim())))){
   kind='upload';extra=[e.accept];
 }else if(role==='tab'){
   const group=e.closest('[role=tablist]');
   if(!group||e.closest('form')||e.form||e.getAttribute('aria-selected')!=='false'||
      !['button','div','span','li'].includes(e.localName))return null;
   const tabs=Array.from(group.querySelectorAll('[role=tab]'));
   const active=tabs.filter(t=>t.getAttribute('aria-selected')==='true');
   if(tabs.length>50||active.length!==1||active[0].matches(':disabled')||
      active[0].closest('a,form,[inert],[aria-disabled=true],[data-private]')||
      active[0].form||!active[0].getClientRects().length)return null;
   kind='tab';extra=tabs.map(t=>[t.id,t.textContent.slice(0,100),
       t.getAttribute('aria-selected'),t.getAttribute('aria-controls')]);
 }else if(e.localName==='input' && e.type==='radio' && e.name && !e.checked){
   const peers=Array.from(document.querySelectorAll('input[type=radio]'))
     .filter(o=>o.name===e.name && o.form===e.form);
   if(peers.length>32 || peers.filter(o=>o.checked).length!==1 || peers.some(o=>
     o.matches(':disabled')||o.readOnly||!o.getClientRects().length||
     getComputedStyle(o).visibility!=='visible'||o.hasAttribute('formaction')||
     o.closest('a,[contenteditable],[hidden],[data-private],[inert],[aria-hidden=true],'+
      '[aria-disabled=true]')||/token|password|secret|otp|credit.card/i.test(o.id)))return null;
   kind='radio';
   extra=peers.map(o=>[o.id,o.value,o.checked,o.labels?.[0]?.textContent.slice(0,128)]);
 }else if(e.localName==='input' && ['date','time'].includes(e.type)){
   const date=e.type==='date';
   const format=date?/^[1-9]\d{3}-\d{2}-\d{2}$/:/^(?:[01]\d|2[0-3]):[0-5]\d$/;
   if(e.value || (e.step&&e.step!==(date?'1':'60')) ||
      (e.min&&!format.test(e.min))||(e.max&&!format.test(e.max))||
      (e.min&&e.max&&e.min>e.max))return null;
   kind=e.type;extra=[e.min,e.max,e.step];
 }else if(e.localName==='input'&&['text','search'].includes(e.type)&&!e.value&&e.pattern){
   if(e.pattern.length>48)return null;
   const pieces=Array.from(e.pattern.matchAll(/(\\d|\[0-9\]|\[a-z\]|\[A-Z\])\{([1-9][0-9]?)\}/g));
   const count=pieces.reduce((sum,m)=>sum+Number(m[2]),0);
   if(!pieces.length||pieces.length>4||pieces.map(m=>m[0]).join('')!==e.pattern||
     count>96||count<e.minLength||e.maxLength>=0&&count>e.maxLength)return null;
   kind='pattern';extra=[e.pattern,e.minLength,e.maxLength];
 }else if(e.localName==='input'&&e.type==='number'&&!e.value&&
          (e.min.includes('.')||e.max.includes('.')||e.step&&e.step!=='1')){
   const bounds=[e.min,e.max,e.step||'1'];
   if(!bounds.every(n=>/^-?[0-9]{1,5}(?:\.[0-9]{1,4})?$/.test(n))||
     +e.min>=+e.max||+bounds[2]<=0)return null;
   kind='stepped';extra=bounds;
 }else if(e.localName==='input' && ['range','number'].includes(e.type)){
   if(e.type==='number'&&e.value!=='')return null;
   if(e.type==='range'&&(getComputedStyle(e).direction!=='ltr'||e.clientWidth<80||
       e.clientWidth<=e.clientHeight*2))return null;
   const min=e.min|| (e.type==='range'?'0':null),max=e.max||(e.type==='range'?'100':null);
   if(![min,max].every(v=>v!==null&&/^-?\d{1,8}$/.test(v))||+min>=+max||
      e.step && e.step!=='1')return null;
   kind=e.type;extra=[min,max,e.step,e.type==='range'?e.value:null];
 }else if(['text','search','textarea'].includes(e.type)&&!e.value&&!e.pattern&&
           e.minLength>=1&&e.minLength<=128&&(e.maxLength<0||e.minLength<=e.maxLength)){
   kind='length';extra=[e.minLength,e.maxLength];
 }else return null;
 const key=[i,kind,e.localName,e.id,e.name,e.type,e.required,e.form?.id,e.dataset.testid,
            e.getAttribute('aria-label'),e.labels?.[0]?.textContent.slice(0,128),extra];
 const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(key)));
 return [i,kind,Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')];
}""".replace("__exposed__", EXPOSED)


def temporal_cases(kind: str, low: str, high: str) -> list[tuple[str, str, int]]:
    """Return (case, local synthetic input, expected browser validity flag)."""
    fmt = "%Y-%m-%d" if kind == "date" else "%H:%M"
    tick = timedelta(days=1) if kind == "date" else timedelta(minutes=1)
    trials = []
    if low:
        start = datetime.strptime(low, fmt)
        if low > ("1000-01-01" if kind == "date" else "00:00"):
            trials.append(("under", (start - tick).strftime(fmt), 2))
        trials.append(("min", low, 0))
    if high:
        end = datetime.strptime(high, fmt)
        trials.append(("max", high, 0))
        if high < ("9999-12-31" if kind == "date" else "23:59"):
            trials.append(("over", (end + tick).strftime(fmt), 3))
    return trials or [("valid", "2000-02-29" if kind == "date" else "12:00", 0)]


async def interact(
    page: Any,
    element: Any,
    kind: str,
    check: dict[str, Any],
    interrupted: Callable[[], bool],
    selector: str,
    during: Callable[[], Awaitable[None]] | None = None,
) -> str | None:
    """Exercise native constraints or reversible UI states. Never submit a form."""
    actual = check["actual"]

    async def sample() -> None:
        check["observed"] = (await capture(page, selector)).state

    if kind == "hover":
        tip = (
            await element.evaluate_handle(
                "e=>document.getElementById(e.getAttribute('aria-describedby'))"
            )
        ).as_element()
        if not tip or await tip.is_visible():
            return "precondition"
        await element.hover(timeout=900)
        check["executed"] = True
        await asyncio.sleep(0.35)
        actual["changed"] = await tip.is_visible()
        await sample()
        await page.mouse.move(-1, -1)
        await asyncio.sleep(0.25)
        actual["restored"] = await tip.evaluate("e=>e.isConnected") and not await tip.is_visible()
    elif kind == "scroll":
        await element.hover(timeout=900)
        await page.mouse.wheel(0, 64)
        check["executed"] = True
        await asyncio.sleep(0.2)
        actual["changed"] = await element.evaluate("e=>e.isConnected&&e.scrollTop>0")
        await sample()
        await page.mouse.wheel(0, -64)
        await asyncio.sleep(0.2)
        actual["restored"] = await element.evaluate("e=>e.isConnected&&e.scrollTop===0")
    elif kind == "upload":
        # Memory only. No user path, disk reads, form submission or network.
        await element.set_input_files(
            {"name": "example.txt", "mimeType": "text/plain", "buffer": b"synthetic"}, timeout=900
        )
        check["executed"] = True
        actual["changed"] = await element.evaluate(
            "e=>e.files.length===1&&e.files[0].size===9&&e.files[0].type==='text/plain'"
        )
        await sample()
        await element.set_input_files([], timeout=900)
        actual["restored"] = await element.evaluate("e=>e.isConnected&&!e.files.length")
    elif kind == "radio":
        original = (
            await element.evaluate_handle("""e=>Array.from(
            document.querySelectorAll('input[type=radio]')).find(o=>
            o.form===e.form && o.name===e.name && o.checked)""")
        ).as_element()
        if not original:
            return "precondition"
        active = """([a,b])=>a.isConnected&&b.isConnected&&a.checked&&!b.checked&&
             a.name===b.name&&a.form===b.form"""
        if not await page.evaluate(active, [original, element]):
            return "precondition"
        await element.check(timeout=900)
        check["executed"] = True
        await sample()
        actual["changed"] = await page.evaluate(active, [element, original])
        if interrupted():
            return "interaction_incomplete"
        if actual["changed"]:
            if during:
                await during()
                if interrupted():
                    return "interaction_incomplete"
            await original.check(timeout=900)
        actual["restored"] = await page.evaluate(active, [original, element])
    elif kind == "tab":
        # Keep handles, so DOM replacement cannot redirect the return click.
        original = (
            await element.evaluate_handle("""e=>e.closest('[role=tablist]')
            .querySelector('[role=tab][aria-selected=true]')""")
        ).as_element()
        if not original:
            return "control_changed"
        assess = """([el,other])=>{
          const g=el.closest('[role=tablist]'), id=el.getAttribute('aria-controls');
          const panel=id && document.getElementById(id);
          return el.isConnected&&other.isConnected&&!!g&&g===other.closest('[role=tablist]')&&
           g.querySelectorAll('[role=tab][aria-selected=true]').length===1&&
           el.getAttribute('aria-selected')==='true'&&other.getAttribute('aria-selected')==='false'&&
           (!id||!!(panel&&panel.getClientRects().length));
        }"""
        if not await page.evaluate(assess, [original, element]):
            return "precondition"
        await element.click(timeout=900)
        check["executed"] = True
        await asyncio.sleep(0.15)
        await sample()
        actual["changed"] = await page.evaluate(assess, [element, original])
        if interrupted():
            return "interaction_incomplete"
        if actual["changed"]:
            if during:
                await during()
                if interrupted():
                    return "interaction_incomplete"
            await original.click(timeout=900)
            await asyncio.sleep(0.15)
        actual["restored"] = await page.evaluate(assess, [original, element])
    elif kind == "range":
        await element.scroll_into_view_if_needed(timeout=700)
        box = await element.bounding_box()
        if not box or not await element.evaluate("e=>e.validity.valid"):
            return "precondition"
        initial = await element.input_value()
        ratio = await element.evaluate(
            "e=>(+e.value-Number(e.min||0))/(Number(e.max||100)-Number(e.min||0))"
        )
        y = box["y"] + box["height"] / 2
        left, right = box["x"] + 5, box["x"] + box["width"] - 5
        start = left + 3 + ratio * (right - left - 6)
        end = right if ratio < 0.5 else left
        hit = "([e,x,y])=>document.elementFromPoint(x,y)===e"
        if not all([await page.evaluate(hit, [element, x, y]) for x in (start, end)]):
            return "precondition"
        await page.mouse.move(start, y)
        await page.mouse.down()
        try:
            await page.mouse.move(end, y, steps=5)
        finally:
            await page.mouse.up()
        check["executed"] = True
        if interrupted():
            return "interaction_incomplete"
        value = await element.input_value()
        actual["changed"] = (
            float(value) > float(initial) if ratio < 0.5 else float(value) < float(initial)
        )
        await sample()
        await element.fill(initial, timeout=900)
        actual["restored"] = await element.input_value() == initial
    else:
        validity = (
            "e=>[e.validity.valid,e.validity.valueMissing,e.validity.rangeUnderflow,"
            "e.validity.rangeOverflow,e.validity.tooShort,"
            "e.validity.stepMismatch,e.validity.patternMismatch]"
        )
        start_flags = await element.evaluate(validity)
        if await element.input_value() != "":
            return "precondition"
        if await element.evaluate("e=>e.required"):
            actual["required_empty"] = start_flags[1] is True
        trials: list[tuple[str, int]]
        if kind in ("date", "time"):
            low_bound, high_bound = await element.evaluate("e=>[e.min,e.max]")
            try:
                temporal = temporal_cases(kind, low_bound, high_bound)
            except (ValueError, OverflowError):
                return "precondition"
            names = [name for name, _, _ in temporal]
            trials = [(v, f) for _, v, f in temporal]
        elif kind in ("stepped", "pattern"):
            if kind == "stepped":
                cases = stepped_cases(*await element.evaluate("e=>[e.min,e.max,e.step]"))
            else:
                cases = format_cases(
                    *await element.evaluate("e=>[e.pattern,e.minLength,e.maxLength]")
                )
            names = [entry[0] for entry in cases]
            trials = [(value, flag) for _, value, flag in cases]
        elif kind == "number":
            names = ["under", "min", "max", "over"]
            low, high = await element.evaluate("e=>[+e.min,+e.max]")
            trials = [(str(low - 1), 2), (str(low), 0), (str(high), 0), (str(high + 1), 3)]
        else:
            size = await element.evaluate("e=>e.minLength")
            trials = [("x" * size, 0)]
            if size > 1:
                trials.insert(0, ("x" * (size - 1), 4))
            names = ["short", "length"][-len(trials) :]
        if kind in ("pattern", "stepped"):
            check["expected"]["cases"] = names
        for name, (value, flag) in zip(names, trials, strict=True):
            if interrupted():
                return "interaction_incomplete"
            await element.fill(value, timeout=800)
            check["executed"] = True
            current = await element.evaluate(validity)
            actual[f"case_{name}"] = (
                await element.input_value() == value and current[flag] and current[0] == (flag == 0)
            )
        await sample()
        await element.fill("", timeout=800)
        actual["restored"] = (
            await element.input_value() == "" and await element.evaluate(validity) == start_flags
        )
    if interrupted():
        return "interaction_incomplete"
    actual["completed"] = 1
    check["result"] = "PASS" if all(actual.values()) else "FAIL"
    return None if actual["restored"] else "restore_failed"
