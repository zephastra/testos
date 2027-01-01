"""A single empty, TestOS-managed copy. Agent choices cannot name paths or rows."""

from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StringConstraints, model_validator

from .web_check import PathRef, Strict, path_ok

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][a-zA-Z0-9_]{0,62}$")]
Action = Literal["create", "update", "delete"]


class Exercise(Strict):
    """The public fixture is the only place where sending captions is allowed."""

    disposable_public_copy: StrictBool
    fixture: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
    port: int = Field(ge=1024, le=65535)
    listing: PathRef
    create: PathRef
    update: PathRef
    delete: PathRef
    assets: PathRef = "/static/"
    reads: list[PathRef] = Field(default_factory=list, max_length=10)
    table: Identifier
    key: Identifier
    key_encoding: Literal["decimal", "base64url-json-tuple"] = "decimal"
    value: Identifier
    cookie: Identifier | None = None
    console: Literal["strict", "record"] = "strict"
    steps: int = Field(default=24, ge=9, le=40)
    seconds: int = Field(default=600, ge=20, le=1200)

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        routes = [self.listing, self.create, self.update, self.delete, *self.reads]
        if (
            not self.disposable_public_copy
            or self.key.lower() == self.value.lower()
            or len(set(routes)) != len(routes)
            or not path_ok(self.assets)
            or self.assets == "/"
            or not self.assets.endswith("/")
            or not path_ok(self.listing)
            or not path_ok(self.create)
            or any(not path_ok(v) for v in self.reads)
            or any(
                v.count("{id}") != 1
                or "{id}" not in v.split("/")
                or not path_ok(v.replace("{id}", "1"))
                for v in (self.update, self.delete)
            )
            or any(v.startswith(self.assets) for v in routes)
            or any("?" in v for v in routes[:4])
        ):
            raise ValueError("Use distinct, exact routes and an owned key for changes")
        return self


class Decision(Strict):
    op: Literal["click", "fill", "pick", "input", "wait", "check", "stop"]
    id: int | None = Field(default=None, ge=1, le=160)
    sample: Annotated[str, StringConstraints(pattern=r"^[A-Za-z][a-zA-Z0-9]{0,19}$")] | None = None
    effect: Action | None = None
    option: int | None = Field(default=None, ge=1, le=200)
    value: Annotated[str, StringConstraints(pattern=r"^[0-9T.:+-]{1,32}$")] | None = None
    example: int | None = Field(default=None, ge=1, le=48)

    @model_validator(mode="after")
    def check_action(self) -> Self:
        if (
            (self.id is not None) != (self.op in ("click", "fill", "pick", "input"))
            or (self.option is not None) != (self.op == "pick")
            or (int(self.value is not None) + int(self.example is not None))
            != int(self.op == "input")
            or (self.sample is not None) != (self.op == "fill")
            or (self.effect and self.op != "click")
        ):
            raise ValueError("Choose only an observed control and the applicable options")
        return self
