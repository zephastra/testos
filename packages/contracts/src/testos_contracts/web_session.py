"""A bounded, in-memory read session. Never turn an observed element into permission."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .web_check import PathRef, Pin, Selector, Strict, WebPlan, path_ok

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


class DisplayGoal(Strict):
    """First visible record and one read-only dialog. No CSS or arbitrary link following."""

    mode: Literal["labels"]
    page: Page
    key: Name
    field: Name
    caption: Name
    after: Prerequisites = Field(default_factory=list, max_length=40)
    destination: None = None
    detail_read: None = None

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if len({self.key, self.field, self.caption}) != 3:
            raise ValueError("Review distinct identity, value and read-only action labels")
        return self


class SessionPlan(Strict):
    format: Literal["web-session/1"] = "web-session/1"
    site: WebPlan
    steps: list[Step] = Field(default_factory=list, max_length=40)
    compare: Comparison | DisplayGoal | None = None
    turns: int = Field(default=20, ge=1, le=64)
    scrolls: int = Field(default=6, ge=0, le=16)

    @model_validator(mode="after")
    def limits(self) -> Self:
        site = self.site
        if site.trial or site.interactions or site.checks or any(v.exercises for v in site.views):
            raise ValueError("Use a read-only scope without legacy operations")
        entries: list[Step | Comparison | DisplayGoal] = list(self.steps)
        if isinstance(self.compare, DisplayGoal) and not isinstance(self, GuidedPlan):
            raise ValueError("Label matching requires a guided session")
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


class PageRead(Strict):
    """Only browser-initiated reads on a registered page, never model-supplied URLs."""

    page: Page
    paths: list[PathRef] = Field(min_length=1, max_length=12)
    limit: int = Field(default=1, ge=1, le=32)
    length: int | None = Field(default=None, ge=1, le=320)
    query: Literal["none", "defaults", "generated"] = "none"
    values: dict[Name, list[Name]] = Field(default_factory=dict, max_length=24)
    integers: dict[Name, int] = Field(default_factory=dict, max_length=12)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if any(not path_ok(p) or "?" in p or p == "/" for p in self.paths):
            raise ValueError("Choose exact reviewed read endpoints")
        if (self.values or self.integers) and self.query != "defaults":
            raise ValueError("Default filters require a constrained query")
        if (
            self.integers.keys() & self.values.keys()
            or any(not 1 <= n <= 10000 for n in self.integers.values())
            or any(not 1 <= len(v) <= 16 for v in self.values.values())
        ):
            raise ValueError("Ambiguous or unbounded defaults")
        return self


class Guide(Strict):
    login_shape: Pin | None = None
    landing_text: Name | None = None
    wait_ms: int = Field(default=30000, ge=1000, le=90000)
    links: dict[str, Name] = Field(default_factory=dict, max_length=40)
    labels: list[Name] = Field(default_factory=list, max_length=32)
    reads: list[PageRead] = Field(default_factory=list, max_length=32)


class GuidedPlan(SessionPlan):
    """An opt-in extension. Existing v1 approvals still hash the unextended model."""

    guide: Guide

    @model_validator(mode="after")
    def bindings(self) -> Self:
        login = self.site.login
        if not login and (self.guide.login_shape or self.guide.landing_text):
            raise ValueError("No login configured")
        if self.compare and not self.compare.caption:
            raise ValueError("Review an explicit read-only detail caption")
        if len(set(self.guide.labels)) != len(self.guide.labels):
            raise ValueError("Repeated label")
        if set(self.guide.links) != {
            str(i) for i, s in enumerate(self.steps, 1) if s.kind == "navigate"
        }:
            raise ValueError("Every navigation needs one reviewed link caption")
        if any(step.kind == "click" and not step.text for step in self.steps):
            raise ValueError("Guided clicks require exact approved captions")
        reserved = {
            p.split("?")[0].split("#")[0]
            for p in [*self.site.reads, *(v.path for v in self.site.views)]
        }
        if login:
            reserved.update((login.post, login.page.split("?")[0].split("#")[0]))
        for group in self.guide.reads:
            if group.page > len(self.site.views):
                raise ValueError("Unregistered read page")
            for path in group.paths:
                if path in reserved or any(path.startswith(p) for p in self.site.static_dirs):
                    raise ValueError("Overlapping read scopes")
                reserved.add(path)
        if self.compare and self.compare.detail_read:
            target = self.compare.detail_read.partition("?")[0].split("/")
            for group in self.guide.reads:
                for path in group.paths:
                    parts = path.split("/")
                    if len(target) == len(parts) and all(
                        a == b or a == "{id}" for a, b in zip(target, parts, strict=True)
                    ):
                        raise ValueError("Detail reads must remain bound to one row")
        return self


def parse_plan(data: dict[str, object]) -> SessionPlan:
    if "intent" in data:
        # Compile the short form before preview so every inferred step is pinned for replay.
        intent = data["intent"]
        guide = data.get("guide", {})
        if (
            not isinstance(intent, dict)
            or not isinstance(guide, dict)
            or set(data) & {"compare", "steps"}
            or "links" in guide
            or set(intent) - {"page", "key", "field", "caption", "via"}
        ):
            raise ValueError("A display intent cannot override other actions")
        display = dict(intent)
        via = display.pop("via", None)
        goal = DisplayGoal.model_validate(dict(**display, mode="labels", after=[1] if via else []))
        if (goal.page != 1) != bool(via) or (via is not None and not isinstance(via, str)):
            raise ValueError("Supply the visible menu label for navigation from the first page")
        data = dict(data)
        del data["intent"]
        data["compare"] = goal.model_dump()
        data["guide"] = dict(guide, links={"1": via} if via else {})
        if via:
            data["steps"] = [
                dict(
                    page=1,
                    kind="navigate",
                    title="Open the verified list link",
                    destination=goal.page,
                )
            ]
    return (GuidedPlan if "guide" in data else SessionPlan).model_validate(data)
