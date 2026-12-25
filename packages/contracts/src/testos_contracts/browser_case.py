"""Explicit public effects. Paths containing {id} can address only the new record."""

import hashlib
import re
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .form import PUBLIC, Name, Route
from .form_shape import FieldShape, PublicSpec

Dynamic = Annotated[
    str, Field(max_length=120, pattern=r"^/(?:[a-zA-Z0-9_-]+/)*\{id\}(?:/[a-zA-Z0-9_-]+)*/?$")
]
MAX_ID = 2**53 - 1


class BrowserSite(PublicSpec):
    """An operator-approved disposable HTTP service, never supplied by a model."""

    port: int = Field(ge=1024, le=65535)
    fixture: str = Field(pattern=r"^[0-9a-f]{32}$")
    role: Name
    login: Route | None = None
    csrf: str | None = Field(default=None, pattern=r"^[a-zA-Z_][a-zA-Z0-9_-]{0,63}$")
    detail: Dynamic | None = None
    listing: list[Name] = Field(default_factory=list, max_length=6)
    learn_detail: bool = False
    require_labels: bool = False

    @model_validator(mode="after")
    def public(self) -> Self:
        if (
            bool(self.detail) != bool(self.listing or self.learn_detail)
            or self.learn_detail
            and self.listing
            or len(set(self.listing)) != len(self.listing)
            or any(PUBLIC.search(x) for x in (self.role, self.detail or "", *self.listing))
            or self.csrf
            and "csrf" not in self.csrf.lower()
        ):
            raise ValueError("Review public detail scope or the anti-forgery field")
        return self

    def validate_rule(self, rule: "BrowserRule") -> None:
        if (
            rule.role != self.role
            or rule.delete
            or rule.via
            or not set(self.listing) <= set(rule.fields.values())
            or self.csrf in rule.fields
        ):
            raise ValueError("Unexpected site scope")
        # Apply the same disjoint-path checks as for two approved dynamic actions.
        if self.detail:
            BrowserRule.model_validate(dict(rule.model_dump(), delete=self.detail))
        if self.login and (
            self.login in (rule.entry, rule.create)
            or any(
                re.fullmatch(re.escape(pattern).replace(r"\{id\}", "[0-9]+"), self.login)
                for pattern in (rule.edit, self.detail)
                if pattern
            )
        ):
            raise ValueError("Login must have its own route")

    def session_ok(self, evidence: dict[str, object]) -> bool:
        if self.login:
            session = evidence.get("session")
            return (
                isinstance(session, dict)
                and set(session) == {"get", "post", "cookie"}
                and type(session["get"]) is int
                and session["get"] == 200
                and type(session["post"]) is int
                and session["post"] in (302, 303)
                and session["cookie"] is True
            )
        return "session" not in evidence


class BrowserRule(PublicSpec):
    source: Name
    role: Name
    entry: Route
    create: Route
    via: list[Route] = Field(default_factory=list, max_length=3)
    edit: Dynamic
    delete: Dynamic | None = None
    sample: int = Field(ge=1, le=MAX_ID)
    table: Name
    key: Name
    fields: dict[Name, Name] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def public(self) -> Self:
        fixed_paths = [self.entry, self.create, *self.via]
        paths = [*fixed_paths, self.edit, self.delete or ""]
        columns = [self.key, *self.fields.values()]
        if (
            any(
                PUBLIC.search(x)
                for x in (*paths, self.source, self.role, self.table, *self.fields, *columns)
            )
            or len(set(paths)) != len(paths)
            or len(set(x.lower() for x in columns)) != len(columns)
            or any(
                re.fullmatch(re.escape(pattern).replace(r"\{id\}", "[0-9]+"), fixed)
                for pattern in paths[-2:]
                if pattern
                for fixed in fixed_paths
            )
        ):
            raise ValueError("Use distinct reviewed public locations and fields")
        if self.delete:
            # Two different templates may coincide for a particular server key.
            left, right = self.edit.split("/"), self.delete.split("/")
            if len(left) == len(right) and all(
                a == b or (a == "{id}" and b.isdigit()) or (b == "{id}" and a.isdigit())
                for a, b in zip(left, right, strict=True)
            ):
                raise ValueError("Overlapping action paths")
        return self

    def operations(self) -> list[str]:
        return ["create", "update"] + (["delete"] if self.delete else [])

    def path(self, action: str, key: int) -> str:
        if action == "create":
            return self.create
        if type(key) is not int or not 1 <= key <= MAX_ID:
            raise ValueError("Missing checked record")
        route = {"update": self.edit, "delete": self.delete}[action]
        if not route:
            raise ValueError("Deletion is outside this plan")
        return route.replace("{id}", str(key))


class TextField(PublicSpec):
    name: Name
    tag: Literal["input", "textarea"]
    shape: FieldShape

    @model_validator(mode="after")
    def text_only(self) -> Self:
        if self.shape.kind != "text" or PUBLIC.search(self.name) or self.shape.sample_length() < 8:
            raise ValueError("Expected public text controls with room for a unique sample")
        return self


class TextForm(PublicSpec):
    index: int = Field(ge=0, le=15)
    controls: list[TextField] = Field(max_length=6)
    submitter: Literal["button", "input"]

    def values(self, rule: BrowserRule, action: str) -> dict[str, str]:
        if action not in rule.operations():
            raise ValueError("Unknown operation")
        names = [] if action == "delete" else list(rule.fields)
        if sorted(c.name for c in self.controls) != sorted(names):
            raise ValueError("Field mapping and page disagree")
        result = {}
        for c in self.controls:
            seed = f"{rule.source}/{action}/{c.name}".encode()
            result[c.name] = ("T" + hashlib.sha256(seed).hexdigest() * 2)[: c.shape.sample_length()]
        return result


class TextSamples(PublicSpec):
    operation: Literal["create", "update"]
    values: dict[
        Annotated[str, Field(pattern=r"^f[1-6]$")],
        Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9]{7,95}$")],
    ] = Field(min_length=1, max_length=6)


class BrowserEntry(PublicSpec):
    """A single public entry can be reviewed before selecting result columns."""

    entry: Route
    role: Name
    pages: list[Route] = Field(default_factory=list, max_length=0)

    @model_validator(mode="after")
    def public_entry(self) -> Self:
        if PUBLIC.search(self.entry) or PUBLIC.search(self.role):
            raise ValueError("Expected public entry and role")
        return self


class BrowserSetup(BrowserEntry):
    """Reviewed read scope. Two concrete links in either order, or only the entry."""

    source: Name
    pages: list[Route] = Field(default_factory=list, max_length=2)
    sample: int = Field(ge=1, le=MAX_ID)
    table: Name
    key: Name
    columns: list[Name] = Field(min_length=1, max_length=6)
    captions: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=12
    )

    @model_validator(mode="after")
    def public(self) -> Self:
        paths = [self.entry, *self.pages]
        names = [self.key, *self.columns]
        if (
            len(self.pages) not in (0, 2)
            or len(set(paths)) != len(paths)
            or len(set(n.lower() for n in names)) != len(names)
            or any(
                PUBLIC.search(s)
                for s in (self.source, self.table, *self.pages, *names, *self.captions)
            )
            or any(not s.isprintable() or s != s.strip() for s in self.captions)
        ):
            raise ValueError("Review the two public links, result columns and captions")
        return self


class BrowserSelection(PublicSpec):
    """No paths, sample values, permissions or verdicts are accepted from a model."""

    create: Name
    update: Name
    assignments: dict[Name, Name] = Field(min_length=2, max_length=12)


class TextDraft(PublicSpec):
    """Synthetic inputs only. The independent record rule remains unchanged."""

    actions: list[TextSamples] = Field(min_length=1, max_length=2)

    def resolve(self, rule: BrowserRule, forms: dict[str, TextForm]) -> dict[str, dict[str, str]]:
        if [a.operation for a in self.actions] != ["create", "update"][: len(self.actions)]:
            raise ValueError("Only a new record may be changed")
        result: dict[str, dict[str, str]] = {}
        seen: set[str] = set()
        for action in self.actions:
            form = forms[action.operation]
            form.values(rule, action.operation)  # Check the independently approved field mapping.
            if set(action.values) != {f"f{i + 1}" for i in range(len(form.controls))}:
                raise ValueError("Unexpected fields")
            values = {}
            for i, control in enumerate(form.controls):
                sample = action.values[f"f{i + 1}"]
                if sample in seen or PUBLIC.search(sample) or not control.shape.accepts(sample):
                    raise ValueError("Invalid synthetic value")
                seen.add(sample)
                values[control.name] = sample
            result[action.operation] = values
        return result
