"""Visible, exact field associations and bounded inspection with no page text output."""

from typing import Any

from .web_check import Missing, Row

TABLES = "table,[role=table],[role=grid]"
PANELS = "dialog,[role=dialog],[aria-modal=true]"
ENTRIES = "button,[role=button]"
CHECKS = ("fields", "entry", "toolbar")

# Do not treat placeholders, hidden labels, titles or adjacent arbitrary spans as values.
PAIRS = r"""
 const present=e=>!!e && !!e.getClientRects().length &&
   !e.closest('[hidden],[inert],[aria-hidden=true],[data-private]') &&
   e.checkVisibility({visibilityProperty:true,opacityProperty:true});
 const pairs=(root,name)=>{
   const found=[];
   for(const key of root.querySelectorAll('dt,th[scope=row]')){
     if(!present(key)||key.innerText.trim()!==name)continue;
     const v=key.nextElementSibling;
     if(key.matches('dt')){
       if(!key.closest('dl') || !v?.matches('dd') || v.nextElementSibling?.matches('dd') ||
          key.previousElementSibling?.matches('dt')) return [null];
     }else if(!key.parentElement.matches('tr') || key.parentElement.cells.length!==2 ||
         key.cellIndex!==0 || !v?.matches('td') || key.rowSpan!==1 || v.rowSpan!==1 ||
         key.colSpan!==1 || v.colSpan!==1) return [null];
     if(!present(v)||v.matches('[contenteditable]')||
        v.querySelector('input,select,textarea,button,[contenteditable],dt,table'))return [null];
     found.push(v);
   }
   return found;
 };
"""

DETAIL = (
    """(panel,[key,field])=>{
"""
    + PAIRS
    + """
 const keys=pairs(panel,key), fields=pairs(panel,field);
 if(!present(panel)||keys.length!==1||fields.length!==1||
     !keys[0]||!fields[0]||keys[0]===fields[0]||
     keys[0].contains(fields[0])||fields[0].contains(keys[0]))return null;
 return [keys[0].innerText.trim(),fields[0].innerText.trim()];
}"""
)

# Inspections are observational only. Roles are identified by reviewed ordinal, not page text.
SURVEY = (
    r"""(table,arg)=>{
"""
    + PAIRS
    + r"""
 const owner='table,[role=grid],[role=table]';
 const rows=[...table.querySelectorAll('tr,[role=row]')].filter(r=>present(r)&&
   r.closest(owner)===table);
 const cells=r=>[...r.querySelectorAll(
    'td,th[scope=row],[role=cell],[role=gridcell],[role=rowheader]')]
    .filter(e=>present(e)&&e.closest('tr,[role=row]')===r);
 const row=rows.find(r=>cells(r).length);
 const cols=row?cells(row):[];
 const pos=e=>cols.findIndex(c=>c.contains(e))+1;
 const targets=[arg.key,arg.field,arg.caption,...arg.labels];
 const ids=e=>[e.innerText,e.getAttribute('aria-label'),e.getAttribute('title'),
      e.getAttribute('data-tooltip'), e.querySelector('svg title')?.textContent,
      ...['aria-labelledby','aria-describedby'].map(a=>
        document.getElementById(e.getAttribute(a)||'')?.innerText)]
   .filter(t=>typeof t==='string'&&t.trim())
   .map(t=>targets.indexOf(t.trim().replace(/^[\p{S}\s\ufe0f]+|[\p{S}\s\ufe0f:：]+$/gu,''))+1)
   .filter(Boolean);
 const hits=[];
 const emit=(kind,e,slot=0)=>hits.push([kind,pos(e),slot]);
 if(arg.checks.includes('fields')){
   const heads=[...table.querySelectorAll('th:not([scope=row]),[role=columnheader]')]
     .filter(h=>present(h)&&h.closest(owner)===table);
   heads.forEach((h,i)=>{
     for(const slot of new Set(ids(h)))hits.push(['header_hint',i+1,slot]);
   });
 }
 if(row&&arg.checks.includes('fields')){
   for(const e of row.querySelectorAll('dt,label,[aria-labelledby],[aria-label],[title],'+
       '[role=status],[aria-describedby],[data-tooltip],abbr,output,span,strong,b')){
     if(!present(e)||e.closest(owner)!==table)continue;
     for(const slot of new Set(ids(e)))emit('field_hint',e,slot);
     if(e.matches('[role=status]'))emit('live_region',e);
   }
 }
 if(row&&arg.checks.includes('entry')){
   for(const e of [row,...row.querySelectorAll('*')]){
     if(!present(e)||e.closest(owner)!==table)continue;
     if(e.hasAttribute('ondblclick'))emit('double_click',e);
     if(e.matches('a[href]'))emit('link',e);
     if(e.hasAttribute('aria-controls')||e.matches('[aria-haspopup=dialog],summary'))
       emit('disclosure',e);
     if(e.matches('button,a,[role=button],[role=link],[onclick],[ondblclick],[tabindex],td,tr')){
       for(const slot of new Set(ids(e)))emit('action_hint',e,slot);
     }
   }
 }
 if(arg.checks.includes('toolbar')){
   for(const e of document.querySelectorAll('label,button,a,[role=button],[role=tab],'+
       '[role=menuitem],summary,h1,h2,h3,legend,select,[aria-label],[title],[aria-controls]')){
     if(!present(e)||e.closest(owner))continue;
     const kind=e.matches('label,select')?'filter':e.matches('[role=tab]')?'tab':
       e.matches('h1,h2,h3,legend')?'heading':'tool';
     for(const slot of new Set(ids(e)))emit(kind,e,slot);
   }
 }
 return hits.slice(0,65);
}"""
)


async def inspect(table: Any, args: Row, checks: list[str]) -> Row:
    raw = await table.evaluate(SURVEY, dict(**args, checks=checks))
    if not isinstance(raw, list) or len(raw) > 64:
        raise Missing("inspection_limit")
    facts = []
    for kind, column, slot in raw:
        if (
            kind
            not in {
                "field_hint",
                "header_hint",
                "live_region",
                "double_click",
                "link",
                "disclosure",
                "action_hint",
                "filter",
                "tab",
                "heading",
                "tool",
            }
            or type(column) is not int
            or not 0 <= column <= 128
            or type(slot) is not int
            or not 0 <= slot <= 3 + len(args["labels"])
        ):
            raise Missing("invalid_inventory")
        facts.append(
            dict(
                kind=kind,
                column=column,
                role=("unknown", "key", "field", "entry")[slot] if slot <= 3 else "other",
                label=max(0, slot - 3),
            )
        )
    return dict(checks=checks, hints=facts)
