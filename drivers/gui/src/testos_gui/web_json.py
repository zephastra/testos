"""Browser-side observation and network permissions for reviewed JSON forms."""

import re
from collections import Counter
from typing import Any

from testos_contracts.web_flow import ClientKey, JsonApi
from testos_kernel.web_exercise import Stop
from testos_kernel.web_flow import Item
from testos_kernel.web_json import decode, key_of, matches, projection

Row = dict[str, Any]
Fields = dict[str, tuple[str, str]]

# Read enabled fields and the explicitly declared immutable key, even if disabled.
PROJECT = r"""(root,arg)=>{
 const controls=[...root.querySelectorAll('input,textarea,select')];
 if (controls.length>128)return null;
 const rows=[];
 for(const el of controls){
   if(el.matches('[type=hidden],[type=button],[type=submit],[type=reset]'))continue;
   if(el.type==='file'||el.type==='password'||el.multiple) return null;
   const mapped=Object.entries(arg.mapping).filter(([_,s])=>el.matches(s));
   if(mapped.length>1)return null;
   const name=mapped.length ? mapped[0][0] : (el.name||el.id);
   if(el.matches(':disabled')&&(!arg.lockedKey||name!==arg.lockedKey))continue;
   if(!name||!arg.fields.includes(name))return null;
   if(arg.element){
      if(el===arg.element)return name;
      continue;
   }
   if(el.type==='radio'&&!el.checked)continue;
   const kind=el.type==='number'?'number':el.type==='checkbox'?'bool':'text';
   const value=kind==='bool'?(el.checked?'True':'False'):el.value;
   if(value.length>8192||kind==='number'&&!value)return null;
   rows.push([name,kind,value]);
 }
 return arg.element?null:rows;
}"""


async def field(root: Any, api: JsonApi, names: list[str], control: Any) -> str:
    raw = await root.evaluate(PROJECT, dict(mapping=api.controls, fields=names, element=control))
    if not isinstance(raw, str) or raw not in names:
        raise Stop("field_not_authorized")
    return raw


async def snapshot(root: Any, api: JsonApi, names: list[str]) -> Row:
    raw = await root.evaluate(
        PROJECT,
        dict(mapping=api.controls, fields=names, lockedKey=api.marker if api.client_key else None),
    )
    if not raw or len(raw) != len({k for k, _, _ in raw}):
        raise Stop("form_scope_changed")
    data = {k: (kind, value) for k, kind, value in sorted(raw)}
    return dict(names=list(data), values=[(k, v) for k, (_, v) in data.items()], typed=data)


class Collection:
    """Short-lived comparison of GET results. Values never enter the receipt."""

    def __init__(self, key: ClientKey, marker: str):
        self.key = key
        self.marker = marker
        self.original: Counter[str] | None = None

    def compare(
        self,
        body: Row,
        rows: list[Item],
        needle: str,
        expected: Fields,
        *,
        filtered: bool,
        absent: bool,
    ) -> bool:
        check = self.key.collection_check
        if not check:
            raise Stop("missing_collection_check")
        records = body.get(check.rows)
        if (
            body.get(self.key.acknowledgement) is not True
            or type(records) is not list
            or type(body.get(check.count)) is not int
            or body[check.count] != len(rows)
            or len(records) != len(rows)
            or len(records) > self.key.row_limit
            or any(type(x) is not dict or type(x.get(self.marker)) is not str for x in records)
            or Counter(x[self.marker].strip() for x in records) != Counter(i.key for i in rows)
        ):
            raise Stop("list_response_incomplete")
        # Compare every original row with multiplicity, including non-displayed properties.
        own = [r for r in records if needle and r[self.marker] == needle]
        if len(own) != int(not absent) or (filtered and len(records) != len(own)):
            raise Stop("list_response_ambiguous")
        if not filtered:
            neighbors = Counter(
                repr(sorted(r.items())) for r in records if not needle or r[self.marker] != needle
            )
            if self.original is None and absent and not needle:
                self.original = neighbors
            if self.original != neighbors:
                raise Stop("other_rows_changed")
        if absent:
            return True
        roots = {re.split(r"[\[.]", col)[0] for col in check.columns}
        data = projection({k: v for k, v in own[0].items() if k in roots})
        if not set(check.columns) <= data.keys() or not set(check.columns) <= expected.keys():
            raise Stop("list_fields_unavailable")
        return all(data[k] == expected[k] for k in check.columns)


async def cells_match(row: Any, key: ClientKey, expected: Fields) -> bool:
    check = key.collection_check
    if not check or await row.count() != 1:
        raise Stop("list_cells_unavailable")
    cells = await row.evaluate(
        """(row,selectors)=>selectors.map(s=>{
        const cells=[...row.querySelectorAll(s)].filter(x=>x.getClientRects().length &&
            x.checkVisibility({opacityProperty:true,visibilityProperty:true}));
        return cells.length===1 ? cells[0].innerText.trim() : null;
    })""",
        list(check.columns.values()),
    )
    if None in cells:
        raise Stop("list_cells_unavailable")
    return all(cells[i] == expected[k][1] for i, k in enumerate(check.columns))


class Exchange:
    """Exactly one request matching the UI projection per armed operation."""

    def __init__(self, api: JsonApi):
        self.api = api
        self.key: str | None = None
        self.expected: Fields = {}
        self.read_path = ""
        self.detail: Row | None = None
        self.read_count = 0

    def path(self, action: str) -> str:
        if action == "create":
            return self.api.collection
        if not self.key:
            raise Stop("record_not_owned")
        return self.api.item.replace("{id}", self.key)

    def permit(self, action: str, method: str, path: str, content: str, data: bytes) -> bool:
        if action not in ("create", "update", "delete") or path != self.path(action):
            return False
        if action == "delete":
            return method == "DELETE" and not data
        return (
            method == ("POST" if action == "create" else self.api.method)
            and re.fullmatch(r"application/json(?:\s*;\s*charset=utf-8)?", content.lower().strip())
            is not None
            and matches(data, self.expected)
        )

    def received(self, purpose: str, status: int, data: bytes) -> None:
        if purpose in ("create", "update", "delete"):
            if status not in (200, 201, 204):
                raise Stop("unconfirmed_response")
            if self.api.client_key:
                body = decode(data)
                if body.get(self.api.client_key.acknowledgement) is not True:
                    raise Stop("unconfirmed_response")
                if purpose == "create":
                    self.key = key_of(
                        {self.api.marker: self.expected[self.api.marker][1]}, self.api.marker
                    )
                if (
                    self.api.response_key in body
                    and key_of(body, self.api.response_key) != self.key
                ):
                    raise Stop("response_identity_mismatch")
            elif purpose == "create":
                self.key = key_of(decode(data), self.api.response_key)
        elif purpose == "item_read":
            if status != 200 or self.read_count:
                raise Stop("ambiguous_detail")
            self.detail = decode(data)
            self.read_count += 1

    def check_detail(self, observed: Row) -> bool:
        if not self.detail or key_of(self.detail, self.api.response_key) != self.key:
            raise Stop("detail_unconfirmed")
        body = self.detail
        # A direct detail read can include server-managed properties. Compare
        # only the approved roots, never include the response in evidence.
        roots = {re.split(r"[\[.]", key)[0] for key in observed["names"]}
        data = projection({k: v for k, v in body.items() if k in roots})
        return bool(data == observed["typed"])
