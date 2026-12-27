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
            "sample_process": "process sampling memory handles 进程 采样 内存",
            "resources_trace": "rss thread handles process resource stability 资源 增长",
            "mujoco_trace": "physics simulation contact collision 物理 仿真 碰撞",
            "route_trace": "mujoco dynamic barrier payload checkpoint 动态障碍 负载 途经点",
            "sweep_trace": "mujoco simulation multi seed 多场景 物理 重放",
            "endurance_trace": "resource soak memory RSS 长时间 稳定性 内存",
            "sustained_trace": "performance latency consecutive 持续退化 延迟",
            "transfer_trace": "correlated debit credit ledger 多账户 对账 转账 关联",
            "recovery_trace": "sqlite commit retry crash fault rollback 故障 注入 恢复 重试",
            "reconcile_trace": "business consistency records events reconciliation 业务 对账 事件",
            "motion_trace": "robotics simulation trajectory collision 机器人 仿真 碰撞 轨迹",
            "api_shape_trace": "openapi contract required fields 接口 契约 必填",
            "idempotency_trace": "duplicate request replay commits 幂等 重复提交",
            "latency_trace": "performance latency 性能 延迟",
            "sequence_trace": "event order 消息 顺序",
            "delivery_trace": (
                "database message cache worker async consistency "
                "数据库 消息 缓存 后台任务 异步 一致性"
            ),
            "outage_trace": "TCP network delay timeout recovery 网络 故障 注入 中断 延迟 超时 恢复",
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
                    "sweep_trace": "mm",
                    "route_trace": "mm",
                    "endurance_trace": "bytes",
                    "sustained_trace": "percent",
                    "reconcile_trace": "zero",
                    "delivery_trace": "zero",
                    "outage_trace": "zero",
                    "transfer_trace": "zero",
                    "recovery_trace": "zero",
                    "motion_trace": "mm",
                    "resources_trace": "bytes",
                    "mujoco_trace": "mm",
                    "latency_trace": "percent",
                    "process_trace": "bytes",
                    "idempotency_trace": "zero",
                    "api_shape_trace": "zero",
                }.get(name, "ms"),
            )
        result.append(data)
    return result


def selection(root: Path, query: str, kind: str) -> list[Row]:
    if kind not in ("", "observer", "driver", "method", "template"):
        raise ValueError("Unknown category")
    from .pack_author import STARTERS

    rows = market(root, query)
    if kind == "template":
        return [
            dict(
                id=r["id"],
                kind=kind,
                version=r["version"],
                plan=r["plan"],
                available=r["dependency_present"] is not False and r.get("compatible", True),
                draft=["trace-plan", r["plan"]["kind"], "<limit>"],
                scaffold=["plugins", "scaffold", "<folder>", "--starter", r["id"]]
                if r["id"] in STARTERS
                else None,
                **(
                    dict(
                        join_example=[
                            "plugins",
                            "scaffold",
                            "<folder>",
                            "--starter",
                            "delivery_join",
                        ],
                        sequence_example=[
                            "plugins",
                            "scaffold",
                            "<folder>",
                            "--starter",
                            "delivery_sequence",
                        ],
                        consumer_example=[
                            "plugins",
                            "scaffold",
                            "<folder>",
                            "--starter",
                            "delivery_consumers",
                        ],
                    )
                    if r["id"] == "delivery_trace"
                    else dict(
                        network_example=[
                            "plugins",
                            "scaffold",
                            "<folder>",
                            "--starter",
                            "network_recovery",
                        ]
                    )
                    if r["id"] == "outage_trace"
                    else {}
                ),
                requires=["reference", "candidate", "limit", "operator_review"],
                execution="NOT_RUN",
            )
            for r in rows
            if "plan" in r
        ]
    return [r for r in rows if not kind or r["kind"] == kind]


def snapshot(root: Path, query: str, kind: str) -> Row:
    items = selection(root, query, kind)
    if not items:
        raise ValueError("Empty selection")
    rows = {r["id"]: r for r in market(root)}
    entries = {}
    for item in items:
        row = rows[item["id"]]
        entries[row["id"]] = dict(
            kind=row["kind"],
            version=row["version"],
            dependency=row["dependency"],
            present=row["dependency_present"],
            requires_version=row.get("requires_version"),
            compatible=row.get("compatible"),
            installation=row["installation"],
            contract=fingerprint(row["contract"]),
            plan=fingerprint(row.get("plan")),
        )
    return dict(format="capability-lock/1", entries=entries)


def plugins(
    action: str = typer.Argument("list"),
    name: str = typer.Argument(""),
    connection: Path | None = None,
    version: str | None = None,
    preview: bool = False,
    project: Path | None = None,
    kind: str = "",
    lockfile: Path | None = None,
    starter: str = "",
    bundle_file: Path | None = None,
    digest: str = "",
) -> None:
    """Search capabilities with search [terms].

    Search by --kind observer, driver, method or template. Lock or verify with --lockfile.
    Use scaffold NEW_FOLDER or validate FOLDER for data-only check packs.
    Test FOLDER compares pure samples to expectations.json without creating a receipt.
    Compare FOLDER --bundle-file PREVIOUS detects changes to the reviewed rules.
    Use --starter METHOD, delivery_sequence, delivery_consumers, delivery_join
    or network_recovery for scaffold. Network rehearsal requires a reviewed run.
    Review FOLDER [--bundle-file PREVIOUS] checks portability, examples and contract changes.
    Bundle FOLDER --bundle-file NEW_FILE exports rules.
    Import NEW_FOLDER --bundle-file FILE previews. Verify rules before adding --digest.
    List, doctor, install, disable, enable, remove or rollback bundled observers.
    """
    from .capability_catalog import describe
    from .connection import selected

    try:
        if action in ("scaffold", "validate", "bundle", "import", "test", "compare", "review"):
            from .pack_author import command

            if any((connection, project, kind, version, preview, lockfile)):
                raise ValueError("Only a package directory is supported")
            command(action, name, starter, bundle_file, digest)
            return
        if starter or digest or bundle_file:
            raise ValueError("Only available for local check packs")
        root = selected(connection, project).bound_project()
        if action in ("lock", "verify"):
            if not lockfile or version is not None or preview:
                raise ValueError("Choose a lock file")
            lock = snapshot(root, name, kind)
            if action == "lock":
                write(lockfile, lock)
                typer.echo(
                    json.dumps(dict(status="LOCKED", digest=fingerprint(lock), execution="NOT_RUN"))
                )
                return
            previous = read(lockfile)
            match = fingerprint(lock) == fingerprint(previous)
            old = previous.get("entries")
            if not isinstance(old, dict):
                raise ValueError("Invalid lock")
            changed = sorted(
                i for i in set(old) | set(lock["entries"]) if old.get(i) != lock["entries"].get(i)
            )
            typer.echo(
                json.dumps(
                    dict(
                        status="MATCH" if match else "DRIFT",
                        changed=changed,
                        execution="NOT_RUN",
                        runtime_verified=False,
                    )
                )
            )
            if not match:
                raise typer.Exit(2)
            return
        if lockfile is not None or (kind and action != "search"):
            raise ValueError("Invalid filter")
        if action == "search":
            if version is not None or preview:
                raise ValueError("Search takes a query only")
            typer.echo(json.dumps(selection(root, name, kind)))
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
        if action in ("bundle", "import", "compare"):
            raise typer.BadParameter(
                "Check bundle format, supported methods, digest and new destination."
            ) from exc
        if action == "test":
            raise typer.BadParameter(
                "Use only pure sample checks and matching expectations.json."
            ) from exc
        if action in ("scaffold", "validate"):
            raise typer.BadParameter(
                "Scaffold needs a new folder. Check testos-checks.json, versions and baselines."
            ) from exc
        raise typer.BadParameter("Check the bundled ID, state, dependency and version.") from exc
