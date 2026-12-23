"""Bounded structural clues for separately approved, disposable local views."""

import hashlib
import json
import os
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .exercises import SELECTOR
from .surface import EXPOSED


def view_suffix(digest: str | None) -> str:
    """Resolve only a pinned public presentation parameter. Never save it or infer it from links."""
    if digest is None:
        return ""
    query = os.environ.get("TESTOS_PUBLIC_VIEW_QUERY", "")
    if (
        not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,31}=[a-zA-Z0-9_-]{1,32}", query)
        or re.search("password|token|secret|credential|session|auth|key|cookie", query, re.I)
        or hashlib.sha256(query.encode()).hexdigest() != digest
    ):
        raise ValueError("Missing or changed public presentation parameter")
    return "?" + query


class ListState(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    index: int = Field(ge=0, lt=500)
    options: int = Field(ge=0, le=100)
    selected: int = Field(ge=0, le=100)
    empty_peers: int = Field(ge=0, lt=500)


class ColumnState(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    index: int = Field(ge=0, lt=100)
    columns: int = Field(ge=1, le=100)
    cells: int = Field(ge=0, le=500)
    blank: int = Field(ge=0, le=500)


class ViewContext(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    lists: list[ListState] = Field(max_length=500)
    columns: list[ColumnState] = Field(max_length=12)

    @model_validator(mode="after")
    def consistent(self) -> "ViewContext":
        if (
            any(
                item.selected > item.options or item.empty_peers >= len(self.lists)
                for item in self.lists
            )
            or any(c.blank > c.cells for c in self.columns)
            or len({c.index for c in self.columns}) != len(self.columns)
            or len({item.index for item in self.lists}) != len(self.lists)
        ):
            raise ValueError("Inconsistent view counts")
        return self

    def signature(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()

    def clue(self, kind: str, index: int) -> dict[str, int]:
        if kind == "multi":
            return next(
                (item.model_dump(exclude={"index"}) for item in self.lists if item.index == index),
                {},
            )
        if kind == "icon_menu":
            return next(
                (c.model_dump(exclude={"index"}) for c in self.columns if c.index == index), {}
            )
        return {}


# Counts only. Omit ambiguous table geometry, editable/private regions and oversized widgets.
_MEASURE = r"""([selector,icons])=>{
 const visible=EXPOSED;
 const controls=Array.from(document.querySelectorAll(selector));
 const skip='[hidden],[inert],[aria-hidden=true],[contenteditable],[data-private]';
 const lists=[],columns=[],svg=document.querySelectorAll('svg');
 if(controls.length>500)return {lists,columns};
 const standalone=e=>!e.closest(skip)&&!e.querySelector('[data-private],[contenteditable]');
 const choices=controls.filter(e=>e.localName==='select'&&e.multiple&&e.options.length<=100&&
   standalone(e)&&visible(e)&&!/password|token|otp|secret|credit.card|cc-|one-time|transaction|webauthn/i
   .test([e.id,e.name,e.autocomplete].join(' ')));
 for(const e of choices){
   lists.push({index:controls.indexOf(e),options:e.options.length,selected:e.selectedOptions.length,
     empty_peers:choices.filter(x=>x!==e&&e.form&&x.form===e.form&&!x.options.length).length});
 }
 for(const index of icons){
   const th=svg[index]?.closest('th'), t=th?.closest('table');
   if(!t||!standalone(th)||!t.tHead||t.tHead.rows.length!==1||th.parentElement!==t.tHead.rows[0]||
      t.rows.length>501||th.parentElement.cells.length>100||
      t.querySelector('[colspan],[rowspan],table')||t.closest(skip))continue;
   const cells=Array.from(t.tBodies).flatMap(b=>Array.from(b.rows,r=>r.cells[th.cellIndex]));
   if(cells.length>500||cells.some(c=>!c||!standalone(c)||
       c.querySelector('input,textarea,select,button,[hidden],[aria-hidden=true]')))continue;
   const shown=cells.filter(visible);
   columns.push({index,columns:th.parentElement.cells.length,cells:shown.length,
       blank:shown.filter(c=>!c.innerText.trim()).length});
 }
 return {lists,columns};
}""".replace("EXPOSED", EXPOSED)


async def measure_view(page: Any, icons: list[dict[str, Any]]) -> ViewContext:
    raw = await page.evaluate(_MEASURE, [SELECTOR, [icon["index"] for icon in icons]])
    return ViewContext.model_validate(raw)
