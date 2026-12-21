"""Operator-approved volatile text on public pages. No selectors or text in results."""

import asyncio
import io
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .exercises import SELECTOR


class DynamicText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    path: str
    tag: Literal["time", "small", "span", "footer", "output"]
    ordinal: int = Field(ge=0, le=499)
    kind: Literal["clock", "duration", "uuid"]


# Only direct, visible, non-interactive text is eligible. The initial and return
# visits must agree on all other text, the control values and the token locations.
PROBE = r"""async ({rules, selector, suggest})=>{
 const patterns={
  clock: /(?<![\d:])(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?![\d:])/g,
  duration: /(?<![\w.,+-])\d{1,7}(?:\.\d{1,6})? ?(?:ms|s)\b/g,
  uuid: /\b[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}\b/gi
 };
 const raw=document.body.innerText;
 const matches=[], hints=[], found=[];
 for (const tag of ["time","small","span","footer","output"]) {
  const els=document.getElementsByTagName(tag);
  for(let i=0;i<Math.min(500,els.length);i++){
   const el=els[i];
   const declared=rules.filter(r=>r.tag===tag && r.ordinal===i);
   if(!suggest&&!declared.length)continue;
   if(el.closest("a,button,label,form,[role],[tabindex],[contenteditable],[data-private]"))continue;
   const nodes=Array.from(el.childNodes).filter(n=>n.nodeType===3);
   for(const kind of Object.keys(patterns)){
    if(!suggest&&!declared.some(r=>r.kind===kind)) continue;
    const hits=nodes.flatMap(n=>Array.from(n.data.matchAll(patterns[kind]),m=>[n,m]));
    if(hits.length!==1)continue;
    const [n,m]=hits[0], token=m[0], start=raw.indexOf(token);
    if(start<0||raw.lastIndexOf(token)!==start||!el.innerText.includes(token))continue;
    const range=document.createRange();
    range.setStart(n,m.index);range.setEnd(n,m.index+token.length);
    const rect=range.getBoundingClientRect();
    if(!rect.width||!rect.height||rect.width>400||rect.height>56||range.getClientRects().length!==1)continue;
    const spec={tag,ordinal:i,kind};
    if(suggest&&hints.length<12) hints.push(spec);
    if(!declared.some(r=>r.kind===kind))continue;
    const box=[Math.floor(rect.left),Math.floor(rect.top),
               Math.ceil(rect.right),Math.ceil(rect.bottom)];
    matches.push({start,stop:start+token.length,kind});
    found.push({...spec,box});
   }
  }
 }
 if(found.length!==rules.length)return {error:"dynamic_text_unmatched",hints};
 let text=raw, end=raw.length;
 for(const it of matches.sort((a,b)=>b.start-a.start)){
  if(it.stop>end) return {error:"dynamic_text_unmatched",hints};
  text=text.slice(0,it.start)+"\u0000"+it.kind+"\u0000"+text.slice(it.stop);
  end=it.start;
 }
 const controls=Array.from(document.querySelectorAll(selector)).slice(0,500)
   .map(e=>[e.localName,e.type,e.disabled,e.checked,e.selectedIndex,e.value,
      e.getAttribute("aria-expanded"),e.getAttribute("aria-pressed")]);
 const bytes=new TextEncoder().encode(JSON.stringify([text,controls]));
 const hash=await crypto.subtle.digest("SHA-256",bytes);
 return {hash:Array.from(new Uint8Array(hash)).join("."),found,hints};
}"""


async def snapshot(page: Any, rules: list[DynamicText], suggest: bool) -> dict[str, Any]:
    args = dict(rules=[r.model_dump() for r in rules], selector=SELECTOR, suggest=suggest)
    previous: dict[str, Any] = await page.evaluate(PROBE, args)
    if not rules:
        return previous
    for _ in range(4):
        await asyncio.sleep(0.12)
        current: dict[str, Any] = await page.evaluate(PROBE, args)
        if current == previous and "hash" in current:
            return current
        previous = current
    return dict(error=previous.get("error", "dynamic_text_unstable"))


def approved_pixel_changes(first: bytes, second: bytes, regions: list[dict[str, Any]]) -> int:
    """Count actual changed pixels within approved text rectangles. Reject any other change."""
    from PIL import Image, ImageChops

    a = Image.open(io.BytesIO(first)).convert("RGB")
    b = Image.open(io.BytesIO(second)).convert("RGB")
    if a.size != b.size:
        return -1
    diff = ImageChops.difference(a, b)
    r, g, blue = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(r, g), blue)
    total = mask.width * mask.height - mask.histogram()[0]
    for region in regions:
        x, y, right, bottom = region["box"]
        if not (
            0 <= x < right <= mask.width
            and 0 <= y < bottom <= mask.height
            and right - x <= 402
            and bottom - y <= 58
        ):
            return -1
        mask.paste(0, (x, y, right, bottom))
    return -1 if mask.getbbox() else total
