"""A bounded, in-memory read session. Never turn an observed element into permission."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .web_check import Selector, Strict, WebPlan, path_ok

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Page = Annotated[int, Field(ge=1, le=100)]
Prerequisites = list[Annotated[int, Field(ge=1, le=40)]]


class Step(Strict):
    """Only the approved alias, action kind and ordinal can be offered to a model."""

    title: Name
    page: Page
    kind: Literal["navigate", "click", "hover", "fill", "select", "check", "scroll", "wait"]
    target: Selector | None = None
    text: Name | None = None
    destination: Page | None = None
    appears: Selector | None = None
    after: Prerequisites = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def scoped(self) -> Self:
        if self.kind == "navigate":
            if not self.destination or self.destination == self.page or self.target or self.text:
                raise ValueError("Navigate to a different registered view")
        elif self.kind == "scroll":
            if self.text or self.destination:
                raise ValueError("Scroll the document or a reviewed container")
        else:
            if bool(self.target) == bool(self.text):
                raise ValueError("Choose one selector or exact visible caption")
            if self.kind != "click" and self.destination:
                raise ValueError("Only navigation and clicks may change pages")
            if self.kind in ("fill", "select", "check") and (self.text or self.appears):
                raise ValueError("A reversible field probe needs an explicit field")
            if self.kind in ("click", "hover") and not (
                self.appears or (self.destination and self.destination != self.page)
            ):
                raise ValueError("A gesture needs an observable transition")
        return self


class Comparison(Strict):
    """One visible data row. Column names and selectors always stay local."""

    page: Page
    table: Selector
    key: Name
    field: Name
    part: Selector | None = None
    opener: Selector
    caption: Name | None = None
    destination: Page | None = None
    detail: Selector
    detail_key: Selector
    detail_field: Selector
    detail_read: str | None = Field(default=None, max_length=260)
    after: Prerequisites = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if self.key == self.field or self.detail_key == self.detail_field:
            raise ValueError("Identity and compared field must be distinct")
        if self.detail_read is not None:
            # Bind one full path segment or one entire query value, never a host or key.
            path, _, query = self.detail_read.partition("?")
            if (
                self.detail_read.count("{id}") != 1
                or not path_ok(self.detail_read.replace("{id}", "x"))
                or not (
                    "{id}" in path.split("/")
                    or any(pair.partition("=")[2] == "{id}" for pair in query.split("&"))
                )
            ):
                raise ValueError("One exact read bound to the selected row is required")
        return self


class SessionPlan(Strict):
    format: Literal["web-session/1"] = "web-session/1"
    site: WebPlan
    steps: list[Step] = Field(default_factory=list, max_length=40)
    compare: Comparison | None = None
    turns: int = Field(default=20, ge=1, le=64)
    scrolls: int = Field(default=6, ge=0, le=16)

    @model_validator(mode="after")
    def limits(self) -> Self:
        site = self.site
        if site.trial or site.interactions or site.checks or any(v.exercises for v in site.views):
            raise ValueError("Use a read-only scope without legacy operations")
        entries: list[Step | Comparison] = list(self.steps)
        if self.compare:
            entries.append(self.compare)
        if len(entries) > self.turns:
            raise ValueError("Not enough turns for this session")
        for n, item in enumerate(entries, 1):
            if (
                max(item.page, item.destination or 1) > len(site.views)
                or max(item.after, default=0) >= n
                or len(set(item.after)) != len(item.after)
            ):
                raise ValueError("Unregistered page or invalid prerequisites")
        return self
