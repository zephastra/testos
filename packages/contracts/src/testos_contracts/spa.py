"""One approved, reversible, JSON-backed edit in a disposable SPA."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .form import PUBLIC, Name, Route
from .form_shape import PublicSpec

Text = Annotated[str, Field(min_length=1, max_length=96)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class PageRead(PublicSpec):
    """Anonymous observation with no session, model or mutation permission."""

    page: Route = "/"
    assets: Route | None = None
    reads: list[Route] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def restricted(self) -> Self:
        if self.assets and self.assets.endswith("/"):
            raise ValueError("Use a specific asset directory")
        return self


class SpaPermissions(PublicSpec):
    """Operator-owned routes and intended change, shared by setup and replay."""

    role: Name
    page: Route
    endpoint: Route
    method: Literal["PATCH", "PUT"] = "PATCH"
    status: int = Field(ge=200, le=299)
    changes: dict[Name, Text] = Field(min_length=1, max_length=6)
    labels: list[Text] = Field(min_length=1, max_length=24)
    reads: list[
        Annotated[
            str,
            Field(max_length=128, pattern=r"^/([a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+(\.[a-zA-Z0-9]+)?$"),
        ]
    ] = Field(min_length=1, max_length=64)
    assets: Route
    refresh: Route | None = None
    suppress: list[Route] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def boundary(self) -> Self:
        if (
            self.endpoint in [self.page, self.refresh, *self.suppress]
            or self.page in self.suppress
            or self.refresh in self.suppress
            or len(set(self.labels)) != len(self.labels)
            or self.assets == "/"
            or self.assets.endswith("/")
            or self.endpoint not in self.reads
            or any(PUBLIC.search(k) for k in [*self.labels, *self.changes])
        ):
            raise ValueError("Review the edit scope, sample and visible labels")
        return self


class SpaAccess(SpaPermissions):
    submit: Text

    @model_validator(mode="after")
    def selected_action(self) -> Self:
        if self.submit not in self.labels:
            raise ValueError("Review the submit action")
        return self


class SpaIntake(SpaPermissions):
    """Local read permissions and a proposed edit ceiling. No executable binding."""

    sign_in: Route
    login_path: Route
    option: tuple[Name, Name] | None = None
    tables: list[Name] = Field(min_length=1, max_length=5)
    before: dict[Name, Text] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def reviewed_intake(self) -> Self:
        if (
            "method" not in self.model_fields_set
            or self.login_path in [self.page, self.endpoint, self.refresh, *self.suppress]
            or len(set(self.tables)) != len(self.tables)
            or len(set(self.reads)) != len(self.reads)
            or set(self.changes) - set(self.before)
            or any(v == self.before[k] for k, v in self.changes.items())
            or len(set(self.before.values())) != len(self.before)
            or any(PUBLIC.search(k) for k in [*self.tables, *self.before])
        ):
            raise ValueError("Review the permitted observation")
        return self


class SpaEdit(SpaAccess):
    """Reviewed synthetic boundary. The agent cannot supply routes, values or predicates."""

    version: Literal["spa-edit/1"] = "spa-edit/1"
    before: dict[Name, Text] = Field(min_length=1, max_length=8)
    projections: dict[Name, tuple[Digest, Digest]] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def reviewed(self) -> Self:
        if (
            set(self.changes) - set(self.before)
            or any(v == self.before[k] for k, v in self.changes.items())
            or len(set(self.before.values())) != len(self.before)
            or any(PUBLIC.search(k) for k in [*self.before, *self.projections])
        ):
            raise ValueError("Review the edit scope, sample and visible labels")
        return self


class CookieLogin(PublicSpec):
    """Names only. The fixture owner supplies credentials in memory."""

    path: Route
    identity: Name
    password_key: Name
    option: tuple[Name, Name] | None = None

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if self.identity == self.password_key or (
            self.option and self.option[0] in (self.identity, self.password_key)
        ):
            raise ValueError("Ambiguous login fields")
        return self


class SpaSetup(SpaAccess):
    """Only explicitly approved, fully public synthetic fixture tables may be sampled."""

    login: CookieLogin
    tables: list[Name] = Field(min_length=1, max_length=5)
    sample: int = Field(ge=1, le=10**9)
    unchanged: list[Name] = Field(default_factory=list, max_length=7)

    @model_validator(mode="after")
    def public_sample(self) -> Self:
        keys = [*self.changes, *self.unchanged]
        if (
            self.login.path in [self.endpoint, self.page, self.refresh, *self.suppress]
            or len(set(self.tables)) != len(self.tables)
            or len(keys) > 8
            or len(keys) != len(set(keys))
            or any(PUBLIC.search(k) for k in [*self.tables, *self.unchanged])
        ):
            raise ValueError("Review the approved sample")
        return self


class Selection(PublicSpec):
    fields: dict[Name, Name] = Field(min_length=1, max_length=6)
    submit: Name

    def validate_against(
        self, plan: SpaEdit, proof: dict[str, str], offered: dict[str, str]
    ) -> None:
        if (
            set(self.fields) != set(plan.changes)
            or any(proof.get(k) != v for k, v in self.fields.items())
            or offered.get(self.submit) != plan.submit
        ):
            raise ValueError("Selection lacks independent proof")
