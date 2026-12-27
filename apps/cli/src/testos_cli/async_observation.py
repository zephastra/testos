"""A pinned observation stage for agent-plan/4, with no producer or write access."""

from __future__ import annotations

import os
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal, Self
from uuid import uuid4

import typer
from pydantic import Field, model_validator

from . import queue_method, redis_reader, trace_check
from .capability_catalog import registry
from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint
from .state_check import ERRORS, Strict

Row = dict[str, Any]
Mode = Literal["eventual", "queue"]


class Endpoint(Strict):
    mode: Mode
    user: str = Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")
    port: int = Field(ge=1024, le=65535)
    key: str = Field(pattern=r"^testos:[A-Za-z0-9_:-]{1,80}$")
    password_file: str

    @model_validator(mode="after")
    def dedicated(self) -> Self:
        if self.user == "default":
            raise ValueError("Use a dedicated read-only account")
        return self


class Profile(Endpoint):
    deadline_ms: int = Field(ge=250, le=10000)
    initial: str | None = Field(default=None, min_length=1, max_length=128)
    expected: str | None = Field(default=None, min_length=1, max_length=128)
    submitted: list[str] = Field(default_factory=list, max_length=64)
    limit_ms: int | None = Field(default=None, ge=1, le=10**9)

    @model_validator(mode="after")
    def validate_rules(self) -> Self:
        if self.mode == "queue":
            if (
                self.initial
                or self.expected
                or self.limit_ms is None
                or not self.submitted
                or len(set(self.submitted)) != len(self.submitted)
                or any(not key.strip() or len(key) > 128 for key in self.submitted)
            ):
                raise ValueError("Supply distinct synthetic IDs and latency limit")
        elif (
            self.submitted
            or self.limit_ms is not None
            or not self.initial
            or not self.expected
            or self.initial == self.expected
            or max(len(self.initial.encode()), len(self.expected.encode())) > 128
        ):
            raise ValueError("Supply different synthetic initial and expected values")
        return self


def location(root: Path, mode: Mode) -> Path:
    if mode not in ("queue", "eventual"):
        raise ValueError("Unknown observation")
    path = home(root) / "async-observer" / (mode + ".json")
    if path.resolve() != path or path.is_relative_to(root.resolve()):
        raise ValueError("Keep profiles outside the project")
    return path


def configured(root: Path, mode: Mode) -> Profile:
    data = read(location(root, mode))
    cfg = Profile.model_validate(data["config"])
    if data["project"] != str(root.resolve()) or cfg.mode != mode:
        raise ValueError("Wrong profile")
    return cfg


def present(root: Path, mode: Mode) -> bool:
    try:
        configured(root, mode)
        return True
    except ERRORS:
        return False


def setup_redis(
    profile: Path, connection_path: Path | None = typer.Option(None, "--connection")
) -> None:
    """Bind a private, read-only synthetic observation profile. No network access."""
    from .connection import operator

    try:
        root = operator(connection_path).bound_project()
        if profile.resolve().is_relative_to(root):
            raise ValueError("Use an external private profile")
        cfg = Profile.model_validate(read(profile.absolute()))
        redis_reader.validate_file(root, Path(cfg.password_file))
        path = location(root, cfg.mode)
        typer.echo(f"{root} · Redis 127.0.0.1:{cfg.port} · {cfg.key} · {cfg.mode}")
        typer.confirm(
            "仅绑定到本机隔离副本的只读账号，覆盖此项目同类配置？", default=False, abort=True
        )
        from . import flow_observer

        with flow_observer.exclusive(root):
            if os.path.lexists(flow_observer.location(root) / "pending.json"):
                raise ValueError("Confirm recovery before changing the observation profile")
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(uuid4().hex + ".tmp")
            write(temp, dict(project=str(root.resolve()), config=cfg.model_dump()))
            temp.replace(path)
        typer.echo("已绑定，尚未授权读取。")
    except ERRORS as exc:
        raise typer.BadParameter(
            "Check the project, external profile and credential file."
        ) from exc


def bind(root: Path, mode: Mode) -> Row:
    cfg = configured(root, mode)
    from .observer_plugins import require

    require(root, "redis_observer")
    names = ["redis_observer", "async_poll"]
    if mode == "queue":
        names.append("queue_delivery")
    plugins = {k: registry().spec(k).version for k in names}
    if not all(registry().spec(k).installed and plugins[k] == "1" for k in names):
        raise ValueError("Missing observation dependency")
    return dict(
        profile=fingerprint(cfg.model_dump()),
        plugins=plugins,
        client=version("redis"),
        deadline_ms=cfg.deadline_ms,
        limit_ms=cfg.limit_ms,
        expected_count=len(cfg.submitted) or 1,
    )


def proposal(root: Path, mode: Mode) -> tuple[Row, Row]:
    from .observer_plugins import status

    if not present(root, mode) or status(root, "redis_observer") != "active":
        return dict(
            status="NEEDS_INPUT",
            objective=mode,
            execution="NOT_RUN",
            release="UNDECIDED",
            missing=["local_read_only_redis_profile_or_client"],
            next_step="Ask the operator to install the Redis extra and run setup-redis.",
        ), {}
    return dict(
        status="DRAFT",
        objective=mode,
        scope=bind(root, mode),
        execution="NOT_RUN",
        release="UNDECIDED",
        next_step="Review locally. Start the isolated producer after sampling begins.",
    ), dict(format="agent-plan/4", observation=mode)


def run(root: Path, mode: Mode, pin: Row) -> Row:
    cfg = configured(root, mode)
    if pin != bind(root, mode) or fingerprint(cfg.model_dump()) != pin["profile"]:
        raise ValueError("Observation scope changed")

    def eventual(sample: bytes | list[bytes], index: int) -> Row:
        if not isinstance(sample, bytes) or not cfg.initial or not cfg.expected:
            raise ValueError("Wrong type")
        if index == 1 and sample != cfg.initial.encode():
            raise ValueError("Stale initial state")
        return dict(complete=sample == cfg.expected.encode(), initial_observed=True)

    observe = (
        registry().resolve("queue_delivery", "method")(cfg.submitted, cfg.limit_ms)
        if mode == "queue"
        else eventual
    )
    poll = registry().resolve("async_poll", "method")
    connect = registry().resolve("redis_observer", "observer")
    try:
        with connect(root, cfg) as sample:
            report: Row = poll(sample, observe, cfg.deadline_ms)
    except ERRORS:
        report = dict(samples=0, reason="unavailable", observations={})
    gate = "INCONCLUSIVE"
    if report["reason"] == "complete" and report["observations"].get("complete") is True:
        if mode == "queue":
            if cfg.limit_ms is None:
                raise ValueError("Missing latency limit")
            gate = trace_check.verdict(queue_method.limits(cfg.limit_ms), report["observations"])
        elif report["observations"].get("initial_observed") is True:
            gate = "PASS"
    return dict(gate=gate, **report)
