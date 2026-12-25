"""Discover and compare a selected public result without retaining page text."""

import re
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ResultRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    slot: int = Field(ge=0, le=99)
    digest: str = Field(pattern="^[a-f0-9]{64}$")


class Watch(ResultRef):
    relation: Literal["changed", "increase", "decrease", "equals", "delta"]
    value: str | None = Field(default=None, pattern=r"^-?(0|[1-9][0-9]{0,8})(\.[0-9]{1,6})?$")

    @model_validator(mode="after")
    def check_value(self) -> Self:
        if (self.relation in ("equals", "delta")) != (self.value is not None):
            raise ValueError("Invalid result constraint")
        if self.relation == "delta" and self.value and Decimal(self.value) == 0:
            raise ValueError("Expected a nonzero change")
        return self


# The selector is fixed. A page can never supply scripts, selectors or a verdict.
READ = r"""async slot=>{
 const list=Array.from(document.querySelectorAll(
   'output,progress,meter,[role="status"],[aria-live],[data-testid]'
 )).slice(0,100);
 async function read(el,i){
   if(!el || el.closest('[data-private],[inert],[hidden],[aria-hidden=true],[contenteditable]')
     || el.matches('input,textarea,select,button,a,form')
     || el.querySelector('input,textarea,select,button,[data-private],[contenteditable]')
     || !el.getClientRects().length || getComputedStyle(el).visibility!=='visible') return null;
   const key=JSON.stringify([i,el.localName,el.id,el.getAttribute('role'),el.dataset.testid,
     el.getAttribute('aria-label')?.slice(0,128),el.parentElement.id,el.getAttribute('aria-live')]);
   const sha=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(key));
   const digest=Array.from(new Uint8Array(sha),v=>v.toString(16).padStart(2,'0')).join('');
   if(slot===null){
     const r=el.getBoundingClientRect();
     return [i,digest,Math.round(r.x+scrollX),Math.round(r.y+scrollY)];
   }
   const text=el.matches('meter,progress')?el.getAttribute('value'):el.innerText?.trim();
   return typeof text==='string' && text.length<=256 ? [digest,text] : null;
 }
 return slot===null?Promise.all(list.map(read)):read(list[slot],slot);
}"""


async def results(page: Any) -> list[dict[str, Any]]:
    found = []
    for item in await page.evaluate(READ, None):
        if item:
            slot, digest, x, y = item
            if all(type(v) is int and abs(v) < 1000000 for v in (x, y)):
                ref = ResultRef(slot=slot, digest=digest)
                found.append(dict(**ref.model_dump(), x=x, y=y))
    return found


async def read_result(page: Any, watch: Watch) -> str | None:
    observed = await page.evaluate(READ, watch.slot)
    if observed and observed[0] == watch.digest and isinstance(observed[1], str):
        return str(observed[1])
    return None


# Compare only unambiguous, single decimal values. Never pick one number out of a paragraph.
NUMBER = re.compile(r"([-+]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)")


def compare(watch: Watch, before: str | None, after: str | None) -> bool | None:
    if before is None or after is None:
        return None
    if watch.relation == "changed":
        return before != after
    if len(after) > 24 or not NUMBER.fullmatch(after):
        return None
    end = Decimal(after.replace(",", ""))
    if len(before) > 24 or not NUMBER.fullmatch(before):
        return None
    start = Decimal(before.replace(",", ""))
    if watch.relation == "equals":
        return end == Decimal(str(watch.value)) and start != end
    if watch.relation == "increase":
        return end > start
    if watch.relation == "decrease":
        return end < start
    return end - start == Decimal(str(watch.value))
