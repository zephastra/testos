"""Explicit browser scope for an authorized, single-origin HTTPS application."""

import re
from typing import Annotated, Literal, Self
from urllib.parse import quote, unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Selector = Annotated[
    str,
    StringConstraints(min_length=1, max_length=180, pattern=r"^[a-zA-Z0-9_.#\[\]='\" \-:()>]+$"),
]
PathRef = Annotated[str, StringConstraints(min_length=1, max_length=320)]
Pin = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


def site_host(origin: str) -> str:
    parsed = urlsplit(origin)
    host = parsed.hostname or ""
    if (
        origin != "https://" + host
        or len(host) > 253
        or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", host
        )
        or host.endswith((".local", ".localhost", ".internal", ".onion"))
    ):
        raise ValueError("Use one canonical HTTPS domain on the standard port")
    return host


def _query_name(name: str) -> bool:
    """Allow canonical UTF-8 letters/digits in keys. Never normalize the approved URL."""
    if not name or not name.isascii():
        return False
    try:
        decoded = unquote(name, errors="strict")
    except UnicodeDecodeError:
        return False
    return all(c.isalnum() or c in "_.~-" for c in decoded) and quote(decoded, safe="") == name


def path_ok(value: str, *, view: bool = False) -> bool:
    """Use browser-canonical paths. Queries are exact, never patterns."""
    path, _, fragment = value.partition("#")
    if "#" in value and (not view or not fragment.startswith("/")):
        return False
    for part in [path] + ([fragment] if fragment else []):
        route, separator, query = part.partition("?")
        if not re.fullmatch(r"/[A-Za-z0-9_./~-]*", route):
            return False
        if "//" in route or set(route.split("/")) & {".", ".."}:
            return False
        if separator:
            for pair in query.split("&"):
                key, equals, raw = pair.partition("=")
                if not equals or not _query_name(key) or not re.fullmatch(r"[A-Za-z0-9_.~-]*", raw):
                    return False
    return True


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Login(Strict):
    mode: Literal["manual", "form"]
    page: PathRef
    post: PathRef
    ready: Selector
    user_field: Selector | None = None
    password_field: Selector | None = None
    submit: Selector | None = None


class View(Strict):
    path: PathRef
    ready: Selector | None = None
    shape: Pin | None = None
    exercises: list[Annotated[int, Field(ge=1, le=300)]] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def require_shape(self) -> Self:
        if self.exercises and (not self.shape or len(set(self.exercises)) != len(self.exercises)):
            raise ValueError("Exercises require observed, unique controls")
        return self


class Readback(Strict):
    page: int = Field(ge=1)
    field: Selector


class Check(Strict):
    source: Readback
    other: Readback | None = None
    expected: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None

    @model_validator(mode="after")
    def meaningful(self) -> Self:
        if (
            (self.other is None) == (self.expected is None)
            or (self.other and self.source.page == self.other.page)
            or (self.expected is not None and not self.expected.strip())
        ):
            raise ValueError("Choose an independent observed field or one approved expectation")
        return self


class Interaction(Strict):
    page: int = Field(ge=1)
    target: Selector
    action: Literal["click", "fill", "select", "check"]
    sample: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    appears: Selector

    @model_validator(mode="after")
    def validate_sample(self) -> Self:
        if (self.action in ("fill", "select")) != (self.sample is not None):
            raise ValueError("Only fill and select need synthetic samples")
        return self


class Trial(Strict):
    """One synthetic text record on a disposable test copy. Both effects are single use."""

    disposable: bool
    recovery_confirmed: bool
    form: int = Field(ge=1)
    field: Selector
    submit: Selector
    create_post: PathRef
    listing: int = Field(ge=1)
    rows: Selector
    remove: Selector
    remove_post: PathRef
    marker_key: Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,40}$")]


class WebPlan(Strict):
    format: Literal["web-check/1"] = "web-check/1"
    origin: str
    role: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,32}$")] = "tester"
    views: list[View] = Field(min_length=1, max_length=100)
    login: Login | None = None
    reads: list[PathRef] = Field(default_factory=list, max_length=128)
    static_dirs: list[PathRef] = Field(default_factory=list, max_length=16)
    checks: list[Check] = Field(default_factory=list, max_length=40)
    interactions: list[Interaction] = Field(default_factory=list, max_length=40)
    trial: Trial | None = None
    requests: int = Field(default=120, ge=1, le=2000)
    settle_ms: int = Field(default=450, ge=100, le=5000)
    seconds: int = Field(default=180, ge=10, le=1200)

    @model_validator(mode="after")
    def scope(self) -> Self:
        site_host(self.origin)
        paths = [v.path for v in self.views]
        if self.login:
            paths.append(self.login.page)
        if len({v.path for v in self.views}) != len(self.views):
            raise ValueError("Repeated page")
        if any(not path_ok(path, view=True) for path in paths):
            raise ValueError("Use canonical, exact, non-secret page paths")
        if any(not path_ok(p) or not p.endswith("/") or p == "/" for p in self.static_dirs):
            raise ValueError("Choose reviewed static subdirectories")
        posts = [self.login.post] if self.login else []
        pages = [i.page for i in self.interactions]
        for rule in self.checks:
            pages.append(rule.source.page)
            if rule.other:
                pages.append(rule.other.page)
        if self.trial:
            pages.extend([self.trial.form, self.trial.listing])
            posts.extend([self.trial.create_post, self.trial.remove_post])
        if max(pages, default=1) > len(self.views):
            raise ValueError("Unknown page")
        if self.trial and not (
            self.trial.disposable
            and self.trial.recovery_confirmed
            and self.views[self.trial.listing - 1].ready
        ):
            raise ValueError("Require an isolated copy, recovery and a loaded listing marker")
        if len(set(posts)) != len(posts) or any("?" in p for p in posts):
            raise ValueError("Use distinct exact POST paths without queries")
        if any(not path_ok(p) for p in self.reads + posts):
            raise ValueError("Invalid endpoint")
        return self
