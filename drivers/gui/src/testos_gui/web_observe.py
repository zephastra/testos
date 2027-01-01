"""Bounded DOM observations. Only counts, flags and reviewed ordinals leave the browser driver."""

from typing import Any

from .native_cases import format_cases, stepped_cases
from .web_check import Missing, Row
from .web_semantics import PAIRS

INVENTORY = """() => {
 const selector = 'a[href],button,input:not([type=hidden]),select,textarea,summary,'+
   '[tabindex],[onclick],[aria-expanded],[role=button],[role=link],[role=menuitem],'+
   '[role=tab],[role=treeitem],[role=switch],[role=combobox]';
 const visible = e => e.getClientRects().length && !e.closest('[inert],[aria-hidden=true]') &&
   e.checkVisibility({opacityProperty:true,visibilityProperty:true});
 const all = document.querySelectorAll('*');
 const info = {controls:0,below_fold:0,disabled:0,cards:0,menus:0,tabs:0,dialogs:0,
   inventory:[],columns:0,
   expanded:0,forms:0,tables:0,rows:0,scroll_regions:0,truncated:all.length>12000};
 for(let i=0; i<Math.min(all.length,12000); ++i){
   const e=all[i];
   if(!visible(e))continue;
   if(e.matches('[role=dialog],dialog,[aria-modal=true]'))info.dialogs++;
   if(e.matches('nav,[role=menu],[role=navigation],[role=tree]'))info.menus++;
   if(e.matches('[role=tab]'))info.tabs++;
   if(e.matches('[aria-expanded=true]'))info.expanded++;
   if(e.matches('form,[role=form]'))info.forms++;
   if(e.matches('table,[role=table],[role=grid]'))info.tables++;
   if(e.matches('th:not([scope=row]),[role=columnheader]'))info.columns++;
   if(e.matches('tr,[role=row]')&&e.querySelector('td,[role=cell],[role=gridcell]'))info.rows++;
   if(e.scrollHeight>e.clientHeight+2 && /^(auto|scroll)$/.test(getComputedStyle(e).overflowY))
      info.scroll_regions++;
   const card=e.matches('div,section,li,article') &&
     (e.hasAttribute('onclick') || (getComputedStyle(e).cursor==='pointer' &&
       getComputedStyle(e.parentElement).cursor!=='pointer'));
   if(card)info.cards++;
   if(card||e.matches(selector)){
     info.controls++;
     const below=e.getBoundingClientRect().top>=innerHeight;
     const disabled=e.matches(':disabled,[aria-disabled=true]');
     if(below)info.below_fold++;
     if(disabled)info.disabled++;
     const type=card?'card':e.getAttribute('role')||
       (e.localName==='input'?e.type:e.localName);
     if(info.inventory.length<100)info.inventory.push([type,below,disabled]);
   }
 }
 return info;
}"""

KINDS = frozenset(
    (
        "card",
        "a",
        "button",
        "summary",
        "select",
        "textarea",
        "link",
        "menuitem",
        "tab",
        "treeitem",
        "checkbox",
        "switch",
        "combobox",
        "number",
        "text",
        "search",
        "radio",
        "date",
        "time",
    )
)


async def inventory(page: Any) -> Row:
    observation = await page.evaluate(INVENTORY)
    counts = (
        "controls",
        "below_fold",
        "disabled",
        "cards",
        "menus",
        "tabs",
        "dialogs",
        "columns",
        "expanded",
        "forms",
        "tables",
        "rows",
        "scroll_regions",
    )
    if not all(type(observation[k]) is int and 0 <= observation[k] <= 12000 for k in counts):
        raise Missing("invalid_inventory")
    data = {key: observation[key] for key in counts}
    data["truncated"] = observation["truncated"] is not False
    items = observation["inventory"]
    if len(items) != min(data["controls"], 100):
        raise Missing("invalid_inventory")
    data["inventory"] = [
        [kind if kind in KINDS else "other", below is True, disabled is True]
        for kind, below, disabled in items
    ]
    return data


# Do not put cell text in a report, a model request or a hash. Reject multi-level headers,
# hidden cells, duplicate keys and merged data instead of guessing column offsets.
LIST = (
    r"""(table, arg) => {
"""
    + PAIRS
    + r"""
 const visible = e => e.getClientRects().length && !e.closest('[hidden],[aria-hidden=true]') &&
    e.checkVisibility({opacityProperty:true,visibilityProperty:true});
 const rows=[...table.querySelectorAll('tr,[role=row]')].filter(e =>
   e.closest('table,[role=table],[role=grid]')===table && visible(e));
 const cells=(r,s)=>[...r.querySelectorAll(s)].filter(c=>
    c.closest('tr,[role=row]')===r && visible(c));
 const headingRows=rows.map(r=>cells(r,'th:not([scope=row]),[role=columnheader]'))
   .filter(c=>c.length);
 if(headingRows.length>1)return {error:'ambiguous_table'};
 const headers=headingRows[0]||[];
 const read=e=>e.innerText.trim();
 const clean=t=>t.replace(/[\u200b\ufeff]/gu,'').trim().replace(/\s+/gu,' ');
 const sort=String.raw`[▲▼△▽▴▾⇅↕↑↓⇵⇧⇩⬆⬇⇑⇓⏶⏷▿▵⮝⮟⇕⯅⯆⇳⬍⏫⏬\s\ufe0f]`;
 const arrow=new RegExp('^'+sort+'+|'+sort+'+$','gu');
 const heading=h=>arg.guided?clean(read(h)).replace(arrow,''):read(h);
 const index=name=>headers.filter(h=>heading(h)===name).length===1?
    headers.findIndex(h=>heading(h)===name):-1;
 const k=index(arg.key), f=index(arg.field);
 const cellSelector='td,th[scope=row],[role=cell],[role=gridcell],[role=rowheader]';
 const data=rows.map(r=>[r,cells(r,cellSelector)])
   .filter(([r,c])=>c.length);
 const inline=arg.byLabel&&data.length?pairs(data[0][0],arg.field):[];
 const inlineOK=inline.length===1 && !!inline[0];
 const named=e=>read(e)===arg.caption && (!arg.byLabel ||
   (!e.closest('a,[aria-labelledby],[aria-disabled=true],form,[form]') &&
    ['aria-label','title'].every(a=>!e.hasAttribute(a)||e.getAttribute(a).trim()===arg.caption)));
 if(arg.inspect){
   const names=[arg.key,arg.field,...arg.labels];
   const hint=t=>clean(t).replace(/^[\p{S}\s\ufe0f]+|[\p{S}\s\ufe0f]+$/gu,'');
   const allHeads=[...table.querySelectorAll('th:not([scope=row]),[role=columnheader]')]
       .filter(e=>e.closest('table,[role=grid],[role=table]')===table);
   const first=data[0];
   const row=first?.[0], actions=[];
   const candidates='button,a,[role=button],[role=link],[onclick],[ondblclick],'+
      '[aria-haspopup],[tabindex],input,select,textarea,[contenteditable],summary';
   if(row)for(const e of [row,...row.querySelectorAll('*')]){
      if(!visible(e)||e.closest('tr,[role=row]')!==row)continue;
      if(!e.matches(candidates)&&!(getComputedStyle(e).cursor==='pointer'&&
          getComputedStyle(e.parentElement).cursor!=='pointer'))continue;
      const a=e.closest('a[href]'), b=e.closest('button');
      const kind=e.matches('input,select,textarea,[contenteditable]')?'field':
        a?'link':b?'button':e.hasAttribute('ondblclick')?'double':'other';
      const blocked=!!e.closest('[inert],:disabled,[aria-disabled=true],[download],form,'+
        '[type=submit],[type=reset],[form],[aria-pressed],[aria-checked],[aria-haspopup=menu],'+
        '[formaction],[formmethod],[contenteditable],[data-private]')||kind==='field'||
        (b?.form&&b.type!=='button');
      const caption=clean(e.innerText||'');
      const titles=[e.title,e.getAttribute('aria-label'),e.getAttribute('data-tooltip')]
         .filter(t=>typeof t==='string'&&t).map(hint);
      const id=arg.labels.findIndex(s=>s===hint(caption)||titles.includes(s))+1;
      const risk=blocked?'blocked':e.matches(arg.opener)&&named(e)?'candidate':
         e.getAttribute('aria-haspopup')==='dialog'?'dialog_hint':'unapproved';
      actions.push([first[1].findIndex(c=>c.contains(e))+1,kind,id,risk,!!a]);
      if(actions.length===33)break;
   }
   const matches=names.map(n=>headers.reduce((a,h,i)=>heading(h)===n?[...a,i+1]:a,[]));
   const hints=names.slice(0,2).map(n=>headers.reduce((a,h,i)=>
       hint(read(h))===n&&heading(h)!==n?[...a,i+1]:a,[]));
   return {rows:data.length,columns:headers.length, matches, actions, hints, inlineOK,
       hidden:names.map(n=>allHeads.filter(h=>!visible(h)&&clean(h.textContent||'').replace(arrow,'')===n).length)};
 }
 if(k<0 || (f<0&&(!inlineOK||headers.some(h=>heading(h)===arg.field))) ||
     (f>=0&&inline.length))return {error:'column_missing_or_ambiguous'};
 if(!data.length)return {error:'no_data_rows'};
 const merged=e=>e.colSpan>1||e.rowSpan>1||
   ['aria-colspan','aria-rowspan'].some(a=>e.hasAttribute(a)&&e.getAttribute(a)!=='1');
 if(data.length>500 || headers.length>128 || headers.some(merged) ||
    data.some(([r,c])=>c.length!==headers.length||c.some((e,i)=>merged(e)||
      e.getAttribute('aria-colindex')!==headers[i].getAttribute('aria-colindex'))))
    return {error:'ambiguous_table'};
 const [r,c]=data[0], id=read(c[k]);
 if(!id||id.length>128||data.filter(([_,cells])=>read(cells[k])===id).length!==1)
    return {error:'identity_missing_or_ambiguous'};
 if(arg.byLabel && (inlineOK && c[k].contains(inline[0]) ||
    [c[k],inlineOK?inline[0]:c[f]].some(e=>e.matches('[contenteditable]')||
         e.querySelector('button,a,input,select,textarea,[contenteditable]'))))
    return {error:'value_missing_or_ambiguous'};
 const fields=inlineOK?inline:arg.part?[...c[f].querySelectorAll(arg.part)].filter(visible):[c[f]];
 if(fields.length!==1||!read(fields[0])||read(fields[0]).length>512)
    return {error:'value_missing_or_ambiguous'};
 if(arg.node && (!r.contains(arg.node)||arg.node.closest('tr,[role=row]')!==r))
    return {error:'row_changed'};
 const links=[...r.querySelectorAll(arg.opener)].filter(e=>visible(e)&&
    (!arg.guided || named(e)));
 if(links.length!==1|| (arg.node && links[0]!==arg.node) ||
    links[0].closest('tr,[role=row]')!==r || (arg.caption && read(links[0])!==arg.caption))
    return {error:'detail_not_confirmed'};
 return {key:id,value:read(fields[0]),node:links[0],count:data.length,
   source:inlineOK?'definition':'column'};
}"""
)


def table_facts(raw: Row, count: int) -> Row:
    """Validate all page-provided fields before they enter the decision stream or evidence."""

    def number(n: Any, high: int) -> int:
        if type(n) is not int or not 0 <= n <= high:
            raise Missing("ambiguous_table")
        return n

    if (
        raw.get("error")
        or len(raw["matches"]) != count + 2
        or len(raw["hidden"]) != count + 2
        or len(raw["hints"]) != 2
    ):
        raise Missing("ambiguous_table")
    cols = number(raw["columns"], 128)
    hits = [[number(i, cols) for i in group] for group in raw["matches"]]
    actions = []
    for column, kind, label, risk, link in raw["actions"][:32]:
        if kind not in {"link", "button", "other", "double", "field"} or risk not in {
            "blocked",
            "candidate",
            "dialog_hint",
            "unapproved",
        }:
            raise Missing("ambiguous_table")
        actions.append(
            dict(
                column=number(column, 128),
                kind=kind,
                label=number(label, count),
                classification=risk,
                link=link is True,
            )
        )
    return dict(
        rows=number(raw["rows"], 500),
        columns=cols,
        key=hits[0],
        field=hits[1],
        inline=raw.get("inlineOK") is True,
        possible_only=[[number(i, cols) for i in group] for group in raw["hints"]],
        other_labels=hits[2:],
        hidden=[number(n, 128) for n in raw["hidden"]],
        controls=actions,
        truncated=len(raw["actions"]) > 32,
    )


LINK = """(e,url)=>{
 const a=e.closest('a[href]');
 return !!a && a.href===url && !a.closest('form,[download],[inert],[aria-disabled=true]') &&
  !e.closest('button,input,select,[contenteditable]') &&
  a.checkVisibility({opacityProperty:true,visibilityProperty:true});
}"""

READ_GESTURE = """e=>{
 const owner=e.closest('button,a[href],[role=button],[role=link],summary,'+
    '[role=tab],[role=menuitem]');
 return !!owner && owner.innerText.trim()===e.innerText.trim() &&
   !owner.closest('form,[form],[aria-pressed],[aria-checked],[aria-haspopup=menu]') &&
   !owner.querySelector('input,textarea,select,[contenteditable]') &&
   !owner.matches('[type=submit],[type=reset],[download]') &&
   owner.checkVisibility({opacityProperty:true,visibilityProperty:true});
}"""

GESTURE = """e => e.isConnected &&
 !e.closest('input,textarea,select,label,[inert],[data-private],[contenteditable],'+
 '[aria-disabled=true],[disabled],a[download],[formaction],[formmethod]') &&
 !e.closest('a[target]:not([target="_self"])') &&
 !(e.closest('button')?.form && e.closest('button').type!=='button') &&
 !e.querySelector('input,textarea,select,button,a[href],[contenteditable]')"""

FIELD = """e=>({
 type:e.localName==='textarea'?'textarea':e.type, empty:e.value==='',
 safe:e.isConnected && !e.readOnly && !e.matches(':disabled') &&
   !e.closest('[inert],[aria-disabled=true],[data-private],[contenteditable]') &&
   !e.form?.querySelector('input[type=password]') && !e.indeterminate &&
   ['','on','off'].includes(e.autocomplete) && !e.multiple,
 min:e.min,max:e.max,step:e.step,low:e.minLength,high:e.maxLength,pattern:e.pattern,
 options:e.options?[...e.options].map(o=>!o.matches(':disabled')&&!o.hidden):[]
})"""


def sample(shape: Row, kind: str, initial: Any) -> Any:
    if not shape["safe"]:
        raise Missing("private_or_disabled")
    control = shape["type"]
    if kind == "check" and control == "checkbox":
        return not initial
    if kind == "select" and control == "select-one" and initial >= 0:
        options = shape["options"]
        if len(options) <= 100 and options[initial]:
            for i, enabled in enumerate(options):
                if i != initial and enabled:
                    return i
    if kind == "fill" and shape["empty"]:
        try:
            if control in ("text", "search", "textarea"):
                low, high = shape["low"], shape["high"]
                if shape.get("pattern"):
                    return format_cases(shape["pattern"], low, high)[0][1]
                size = min(96 if high < 0 else high, max(6, low))
                if 0 < size <= 96 and size >= low:
                    return "TestOS"[:size].ljust(size, "x")
            if control == "number":
                return stepped_cases(shape["min"], shape["max"], shape["step"])[1][1]
        except (ValueError, ArithmeticError):
            pass
    raise Missing("unsupported_field_constraints")
