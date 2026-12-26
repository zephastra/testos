"""Operator-owned project installations of trusted, bundled observer plugins."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import typer
from pydantic import Field

from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint
from .state_check import ERRORS, Strict

Row = dict[str, Any]
# Pre-existing observers stay active for legacy plans unless explicitly disabled.
LEGACY = {"redis_observer", "postgresql_live_projection", "mysql_live_projection"}


class Install(Strict):
    state: Literal["active", "disabled", "removed"]
    version: str = Field(pattern=r"^[0-9]{1,5}$")
    protocol: Literal["observer/1"] = "observer/1"


class Slot(Strict):
    project: str
    plugin: str
    current: Install
    previous: Install | None = None


def bundled() -> dict[str, str]:
    from .capability_catalog import registry

    return {s.id: s.version for s in registry().entries() if s.factory and s.kind == "observer"}


def location(root: Path, name: str) -> Path:
    if name not in bundled():
        raise ValueError("Only trusted observers are installable")
    path = home(root) / "observers" / (name + ".json")
    if path.resolve() != path or path.is_relative_to(root.resolve()):
        raise ValueError("Keep installation state outside project")
    return path


def load(root: Path, name: str) -> Slot:
    path = location(root, name)
    pin = fingerprint(str(root.resolve()))
    if not os.path.lexists(path):
        return Slot(
            project=pin,
            plugin=name,
            current=Install(state="active" if name in LEGACY else "removed", version="1"),
        )
    slot = Slot.model_validate(read(path))
    if slot.project != pin or slot.plugin != name:
        raise ValueError("Installation does not belong to project")
    return slot


def status(root: Path, name: str) -> str:
    from .capability_catalog import registry

    try:
        cfg = load(root, name).current
        if cfg.state != "active":
            return cfg.state
        spec = registry().spec(name)
        if cfg.version != spec.version or spec.version != "1":
            return "incompatible"
        if not spec.installed:
            return "missing_dependency"
        return "active"
    except ERRORS:
        return "invalid"


def require(root: Path, name: str) -> None:
    if status(root, name) != "active":
        raise ValueError("Observer not active or incompatible")


def transition(slot: Slot, action: str, version: str | None) -> Install:
    from .capability_catalog import registry

    if version is not None and action != "install":
        raise ValueError("Version is only for install")
    old = slot.current
    if action == "install":
        new = Install(state="active", version=version or bundled()[slot.plugin])
    elif action == "enable" and old.state == "disabled":
        new = old.model_copy(update={"state": "active"})
    elif action == "disable" and old.state == "active":
        new = old.model_copy(update={"state": "disabled"})
    elif action == "remove" and old.state != "removed":
        new = old.model_copy(update={"state": "removed"})
    elif action == "rollback" and slot.previous:
        new = slot.previous
    else:
        raise ValueError("Unsupported transition")
    if new.state == "active":
        spec = registry().observer_manifest(slot.plugin)
        if (
            new.version != "1"
            or new.version != spec["version"]
            or new.protocol != spec["protocol"]
            or not spec["available"]
        ):
            raise ValueError("Incompatible observer")
    return new


def manage(
    root: Path, action: str, name: str, version: str | None = None, *, preview: bool = False
) -> Row:
    from .capability_catalog import registry

    path = location(root, name)
    if preview:
        current = load(root, name)
        proposed = transition(current, action, version)
        return dict(
            manifest=registry().observer_manifest(name),
            before=current.current.model_dump(),
            after=proposed.model_dump(),
            rollback_available=current.previous is not None,
            execution="NOT_RUN",
            changed=False,
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(".lock")
    lock.mkdir()
    try:
        slot = load(root, name)
        old = slot.current
        new = transition(slot, action, version)
        if new.state == "active":
            registry().resolve(name, "observer", new.version)
        if old != new or not path.exists():
            slot.current, slot.previous = new, old
            tmp = path.with_name(uuid4().hex + ".tmp")
            write(tmp, slot.model_dump())
            tmp.replace(path)
        return dict(id=name, version=new.version, state=status(root, name), execution="NOT_RUN")
    finally:
        lock.rmdir()


def market(root: Path, query: str = "") -> list[Row]:
    """Search the host catalog without loading plugin code or opening a connection."""
    from .capability_catalog import describe, registry

    terms = query.casefold().split()
    catalog = registry()
    result = []
    for item in describe(root):
        name = item["id"]
        spec = catalog.spec(name)
        observer = item["kind"] == "observer" and spec.factory is not None
        trace = name.endswith("_trace")
        labels = {
            "motion_trace": "robotics simulation trajectory collision 机器人 仿真 碰撞 轨迹",
            "api_shape_trace": "openapi contract required fields 接口 契约 必填",
            "idempotency_trace": "duplicate request replay commits 幂等 重复提交",
            "latency_trace": "performance latency 性能 延迟",
            "sequence_trace": "event order 消息 顺序",
            "queue_trace": "delivery 队列 投递",
            "process_trace": "stability memory 长稳 内存",
        }
        tags = labels.get(name, "")
        text = " ".join(
            [name, tags, item["kind"], item["objective"] or "", item["installation"]]
        ).casefold()
        if not all(t in text for t in terms):
            continue
        data = dict(
            **item,
            source="bundled",
            tags=tags,
            installable=observer,
            offline_trace=trace,
            execution="NOT_RUN",
        )
        if observer:
            data["manifest"] = catalog.observer_manifest(name)
            data["preview_action"] = {
                "active": "disable",
                "removed": "install",
                "disabled": "enable",
            }.get(item["installation"])
        if trace:
            data["plan"] = dict(
                kind=name.removesuffix("_trace"),
                format="trace-check/1",
                unit={
                    "motion_trace": "mm",
                    "latency_trace": "percent",
                    "process_trace": "bytes",
                    "idempotency_trace": "zero",
                    "api_shape_trace": "zero",
                }.get(name, "ms"),
            )
        result.append(data)
    return result


def plugins(
    action: str = typer.Argument("list"),
    name: str = typer.Argument(""),
    connection: Path | None = None,
    version: str | None = None,
    preview: bool = False,
    project: Path | None = None,
) -> None:
    """Search capabilities with search [terms].

    List, doctor, install, disable, enable, remove or rollback bundled observers.
    """
    from .capability_catalog import describe
    from .connection import selected

    try:
        root = selected(connection, project).bound_project()
        if action == "search":
            if version is not None or preview:
                raise ValueError("Search takes a query only")
            typer.echo(json.dumps(market(root, name)))
            return
        if action in {"list", "doctor"}:
            entries = [
                e for e in describe(root) if e["id"] in bundled() and (not name or e["id"] == name)
            ]
            if not entries or version is not None or preview:
                raise ValueError("Unknown observer")
            typer.echo(json.dumps(entries))
            if action == "doctor" and any(
                e["installation"] in ("invalid", "incompatible", "missing_dependency")
                or (e["installation"] == "active" and not e["configured"])
                for e in entries
            ):
                raise typer.Exit(2)
            return
        typer.echo(json.dumps(manage(root, action, name, version, preview=preview)))
    except ERRORS as exc:
        raise typer.BadParameter("Check the bundled ID, state, dependency and version.") from exc
