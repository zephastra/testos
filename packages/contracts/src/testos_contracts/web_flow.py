"""Approved scope for a single browser-only record in a recoverable test deployment."""

import re
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StringConstraints, model_validator

from .web_check import PathRef, Selector, Strict, path_ok, site_host
from .web_exercise import Identifier

Caption = Annotated[str, StringConstraints(min_length=1, max_length=64, strip_whitespace=True)]
Name = Annotated[str, StringConstraints(pattern=r"^[\p{L}_][\p{L}0-9_.\[\]-]{0,79}$")]
KEY = r"[a-zA-Z0-9_-]{1,80}"


def route_key(template: str, path: str) -> str | None:
    prefix, suffix = template.split("{id}")
    match = re.fullmatch(re.escape(prefix) + "(" + KEY + ")" + re.escape(suffix), path)
    return match[1] if match else None


class Dialog(Strict):
    """Scoped locators for opening a record again without guessing a URL."""

    row_key: Annotated[str, StringConstraints(pattern=r"^(?:id|data-[a-z0-9_-]+)$")] | None = None
    edit: Selector
    remove: Selector
    confirm: Selector
    commit: Selector


class CollectionCheck(Strict):
    """Names in the list response and exact visible cells to compare with the editor."""

    rows: Name
    count: Name
    columns: dict[Name, Selector] = Field(min_length=1, max_length=40)


class ClientKey(Strict):
    """The immutable marker itself is the record key, visible in a single cell."""

    cell: Selector
    acknowledgement: Name
    row_limit: int = Field(default=200, ge=1, le=1000)
    collection_check: CollectionCheck | None = None


class QueryForm(Strict):
    field: Selector
    submit: Selector


class JsonApi(Strict):
    collection: PathRef
    item: PathRef
    method: Literal["PATCH", "PUT"]
    editor: Selector = "form"
    marker: Name
    response_key: Name
    client_key: ClientKey | None = None
    dialog: Dialog | None = None
    detail_read: StrictBool = False
    search_read: PathRef | None = None
    query_form: QueryForm | None = None
    controls: dict[Name, Selector] = Field(default_factory=dict, max_length=40)


class Flow(Strict):
    format: Literal["web-flow/1", "web-flow/2"]
    api: JsonApi | None = None
    isolated_recoverable: StrictBool
    public_local_labels: StrictBool = False
    origin: PathRef
    cookie: Identifier | None = None
    listing: PathRef
    ready: Selector
    rows: Selector
    create: PathRef
    update: PathRef
    delete: PathRef
    search: PathRef | None = None
    reads: list[PathRef] = Field(default_factory=list, max_length=24)
    assets: PathRef = "/static/"
    # These names bound the POST body, not the model's choice of a UI control.
    fields: list[Name] = Field(min_length=1, max_length=40)
    hidden: list[Name] = Field(default_factory=list, max_length=12)
    captions: list[Caption] = Field(default_factory=list, max_length=96)
    samples: list[Caption] = Field(default_factory=list, max_length=48)
    cleanup_if_interrupted: StrictBool
    console: Literal["strict", "record"] = "strict"
    steps: int = Field(default=48, ge=8, le=96)
    seconds: int = Field(default=600, ge=15, le=1200)
    settle_ms: int = Field(default=350, ge=100, le=3000)
    requests: int = Field(default=600, ge=20, le=1200)

    @property
    def local(self) -> bool:
        return self.origin.startswith("http://127.0.0.1:")

    @property
    def has_search(self) -> bool:
        return bool(self.search or (self.api and self.api.query_form))

    @model_validator(mode="after")
    def reviewed(self) -> Self:
        if bool(self.api) != (self.format == "web-flow/2"):
            raise ValueError("Use version 2 only for a reviewed JSON API")
        if not self.isolated_recoverable:
            raise ValueError("An isolated recoverable deployment is required")
        if self.local:
            match = re.fullmatch(r"http://127\.0\.0\.1:([1-9]\d{3,4})", self.origin, re.ASCII)
            if not match or not 1024 <= int(match[1]) <= 65535:
                raise ValueError("Expected one isolated loopback port")
        else:
            site_host(self.origin)
            if self.public_local_labels:
                raise ValueError("Remote labels require explicit review")
        if len(set(self.fields + self.hidden)) != len(self.fields + self.hidden):
            raise ValueError("Overlapping field permissions")
        if self.search and (
            self.search.count("{sample}") != 1
            or "={sample}" not in self.search
            or not path_ok(self.search.replace("{sample}", "x"))
            or self.search.partition("?")[0] != self.listing
        ):
            raise ValueError("Expected a single scoped listing query")
        dialog = self.api and self.api.dialog
        fixed = [self.listing, *self.reads] if dialog else [self.listing, self.create, *self.reads]
        if (
            "?" in self.listing
            or "?" in self.create
            or not path_ok(self.assets)
            or self.assets == "/"
            or not self.assets.endswith("/")
            or len(set(fixed)) != len(fixed)
            or any(not path_ok(p) for p in fixed)
            or any(p.startswith(self.assets) for p in [*fixed, self.update, self.delete])
        ):
            raise ValueError("Overlapping flow paths")
        if api := self.api:
            if api.query_form and (self.search or not api.search_read or not api.dialog):
                raise ValueError("An in-place query requires its own exact read and a dialog")
            if api.client_key:
                check = api.client_key.collection_check
                if check and (
                    api.collection not in self.reads
                    or (self.has_search and not api.search_read)
                    or len({check.count, check.rows, api.client_key.acknowledgement}) != 3
                    or api.marker not in check.columns
                    or not set(check.columns).issubset(self.fields)
                    or len(set(check.columns.values())) != len(check.columns)
                ):
                    raise ValueError("Expected approved reads and distinct list fields")
                if (
                    not api.dialog
                    or api.dialog.row_key
                    or api.response_key != api.marker
                    or api.client_key.acknowledgement in self.fields
                    or len(self.fields) < 2
                ):
                    raise ValueError(
                        "Use one immutable client key and an independent acknowledgement"
                    )
            elif api.dialog and not api.dialog.row_key:
                raise ValueError("Expected a record key attribute")
            if (
                self.hidden
                or api.marker not in self.fields
                or not set(api.controls).issubset(self.fields)
                or not path_ok(api.collection)
                or "?" in api.collection
                or api.item.count("{id}") != 1
                or "{id}" not in api.item.split("/")
                or "?" in api.item
                or not path_ok(api.item.replace("{id}", "1"))
                or any(p.startswith(self.assets) for p in [api.item, api.collection])
                or any(route_key(api.item, p.partition("?")[0]) for p in [*fixed, api.collection])
                or api.collection == self.listing
                or (
                    api.search_read is not None
                    and (
                        not self.has_search
                        or api.search_read.count("{sample}") != 1
                        or "={sample}" not in api.search_read
                        or not path_ok(api.search_read.replace("{sample}", "x"))
                        or api.search_read.partition("?")[0] != api.collection
                    )
                )
            ):
                raise ValueError("Expected exact collection, item and field permissions")
            if dialog:
                if not self.listing == self.create == self.update == self.delete:
                    raise ValueError("Dialogs must stay on the approved list page")
                return self
        for template in (self.update, self.delete):
            if (
                template.count("{id}") != 1
                or "{id}" not in template.split("/")
                or "?" in template
                or not path_ok(template.replace("{id}", "1"))
                or any(route_key(template, p.partition("?")[0]) for p in fixed)
            ):
                raise ValueError("Use a separate record-bound path")
        left, right = self.update.split("/"), self.delete.split("/")
        if len(left) == len(right) and all(
            a == b or "{id}" in (a, b) for a, b in zip(left, right, strict=True)
        ):
            raise ValueError("Overlapping change routes")
        return self
