"""An assistant chooses samples and a bounded operation. Binding field names is observational."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .web_check import PathRef, Selector, Strict, path_ok, site_host
from .web_flow import Caption, Name

Sample = Annotated[str, StringConstraints(min_length=1, max_length=256, pattern=r"^[^\p{C}]+$")]


class FormIntent(Strict):
    format: Literal["form-intent/1"]
    origin: PathRef
    isolated_recoverable: Literal[True]
    listing: PathRef
    reads: list[PathRef] = Field(max_length=16)
    query: Selector
    find: Caption
    results: PathRef
    rows: Name
    total: Name
    acknowledgement: Name
    identity: Name
    row: Selector
    empty_hint: Selector | None = None
    editor: Selector
    add: Caption
    edit: Caption
    save: Caption
    remove: Caption
    confirm: Selector
    commit: Caption
    collection: PathRef
    item: PathRef
    method: Literal["PUT", "PATCH"] = "PUT"
    samples: list[Sample | int | bool] = Field(min_length=3, max_length=40)
    change: int = Field(ge=1, le=40)
    replacement: Sample
    numeric: list[int] = Field(default_factory=list, max_length=20)
    settle_ms: int = Field(default=700, ge=100, le=3000)

    @model_validator(mode="after")
    def check(self) -> Self:
        site_host(self.origin)
        fixed = [self.listing, self.collection, *self.reads]
        search = self.results.replace("{marker}", "A")
        keys = [pair.partition("=")[0] for pair in search.partition("?")[2].split("&")]
        if (
            self.results.count("{marker}") != 1
            or len(keys) != len(set(keys))
            or self.row == self.empty_hint
            or not any(
                part.endswith("={marker}") for part in self.results.partition("?")[2].split("&")
            )
            or self.item.count("{id}") != 1
            or "{id}" not in self.item.split("/")
            or len(set(fixed)) != len(fixed)
            or len({self.rows, self.total, self.acknowledgement}) != 3
            or any(not path_ok(p) for p in [*fixed, search, self.item.replace("{id}", "A")])
            or any("?" in p for p in [self.listing, self.collection, self.item])
            or self.samples.count("@marker") != 1
            or self.samples.count("@reference") != 1
            or self.change > len(self.samples)
            or type(self.samples[self.change - 1]) is not str
            or self.samples[self.change - 1] in ("@marker", "@reference", self.replacement)
            or self.replacement in ("@marker", "@reference")
            or any(type(i) is int and not 1 <= i <= 200 for i in self.samples)
            or any(
                i < 1 or i > len(self.samples) or self.samples[i - 1] in ("@marker", "@reference")
                for i in self.numeric
            )
        ):
            raise ValueError(
                "Require exact routes, two independent synthetic markers and a separate edit"
            )
        return self
