"""Stable, project-scoped stdio link. Only the local operator can publish a new grant."""

import asyncio
import csv
import io
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer

from . import agent_kit, data_check, professional
from .agent_profiles import profiles
from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]
LINK = "connection.json"
CLIENTS = {"codex": "codex.toml", "workbuddy": "workbuddy.json", "openclaw": "openclaw.json"}


def directory(connection: Path | None) -> Path:
    root = (connection or Path.home() / ".testos" / "alpha").absolute()
    if root.resolve() != root:
        raise ValueError("Use a private folder without redirects")
    return root


def start(root: Path, project: Path | None) -> None:
    if project and (not project.is_dir() or root.is_relative_to(project.resolve())):
        raise ValueError("Keep approvals outside the project")
    root.mkdir(mode=0o700, parents=True)
    if project is None:
        project = root / "sample"
        project.mkdir()
        for name, rows in (("expected", "A,15\nB,30"), ("actual", "A,30\nB,15")):
            with (project / (name + ".csv")).open("x", encoding="utf8") as stream:
                stream.write("region,total\n" + rows + "\n")
        write(
            project / "testos.json",
            dict(
                reference="expected.csv",
                export="actual.csv",
                rules=dict(
                    kind="csv-export",
                    columns={"region": "string", "total": "integer"},
                    unique=["region"],
                ),
            ),
        )
    info = dict(format="agent-link/1", id=uuid4().hex, project=str(project.resolve()))
    write(root / LINK, info)
    profiles(root, ["agent-link-serve", str(root), fingerprint(info)])


def guidance(report: Row) -> Row:
    if report.get("state") != "COMPLETED":
        return report
    if report["gate"] == "BLOCK":
        if "difference" in report:
            action = "Compare rows by key. Fix the producer and preserve the reference."
        elif "database" in report or "files" in report:
            action = "Inspect local state and integrity changes. Preserve the baseline."
        else:
            action = "Review failed checks and execution status. Preserve the criteria."
        action += " Then ask the operator to run testos recheck --confirm."
    elif report["gate"] == "PASS":
        action = "Only the approved check passed. Report the receipt and remaining gaps."
    else:
        action = "Evidence is incomplete. Review the local run before requesting another approval."
    return dict(report, next_step=action)


class Connection:
    def __init__(self, root: Path, pin: str) -> None:
        self.root, self.pin = root, pin
        self.seen: str | None = None
        self.project = self.bound_project()

    def bound_project(self) -> Path:
        info = read(self.root / LINK)
        path = Path(info["project"])
        if (
            info["format"] != "agent-link/1"
            or fingerprint(info) != self.pin
            or path.resolve(strict=True) != path
            or not path.is_dir()
        ):
            raise ValueError("Connection changed")
        return path

    def inspect_project(self) -> Row:
        project = self.bound_project()
        inventory = professional.inspect(project)
        candidates = []
        if (project / "testos.json").is_file():
            candidates.append("review_local_plan")
        if inventory["candidate_gets"]:
            candidates.append("review_api_contract")
        if inventory["tests"]:
            candidates.append("review_project_tests")
        return dict(
            inventory,
            suggestions=candidates,
            next_step="Call inspect_test first. Only data and state plans are supported.",
        )

    def active(self) -> agent_kit.Session | None:
        self.bound_project()
        pointer = self.root / "active.json"
        if not os.path.lexists(pointer):
            return None
        current = read(pointer)
        if not re.fullmatch("[0-9a-f]{64}", current["id"]):
            raise ValueError("Invalid session")
        session = agent_kit.Session(self.root / current["id"], current["grant"])
        if Path(session.ticket["plan"]).parent != self.project:
            raise ValueError("Wrong project")
        return session

    def inspect(self) -> Row:
        self.seen = None
        current = self.active()
        if not current:
            return dict(
                state="NEEDS_APPROVAL",
                next_step="Ask the operator to review testos approve --confirm.",
            )
        report = current.inspect()
        self.seen = current.grant
        return report

    def result(self) -> Row:
        current = self.active()
        return guidance(current.result()) if current else dict(state="NEEDS_APPROVAL")

    def run(self) -> Row:
        current = self.active()
        if not current or self.seen != current.grant:
            return dict(
                state="INSPECT_FIRST", next_step="Call inspect_test to review the current approval."
            )
        return guidance(current.run())


def operator(connection: Path | None) -> Connection:
    root = directory(connection)
    return Connection(root, fingerprint(read(root / LINK)))


def draft_export(reference: str, actual: str, key: str, connection: Path | None = None) -> None:
    """Draft an exact-text CSV comparison from a reference header and an explicit key."""
    try:
        link = operator(connection)
        for name in (reference, actual):
            if name != Path(name).name or not name.lower().endswith(".csv"):
                raise ValueError("Choose adjacent CSV files")
        sample = data_check.sample(link.project, reference)
        columns = next(csv.reader(io.StringIO(sample.decode("utf-8-sig")), strict=True), [])
        config = data_check.DataPlan.model_validate(
            dict(
                reference=reference,
                export=actual,
                rules=dict(
                    kind="csv-export", columns=dict.fromkeys(columns, "string"), unique=[key]
                ),
            )
        )
        _, baseline = data_check.observe(sample, config.rules, link.root)
        if not baseline:
            raise ValueError("Missing reference records")
        data_check.sample(link.project, actual)
        write(link.project / "testos.json", config.model_dump(exclude_none=True))
        typer.echo(
            json.dumps(
                dict(
                    status="DRAFT",
                    columns=len(columns),
                    records=len(baseline),
                    comparison="reference columns as text",
                    execution="NOT_RUN",
                )
            )
        )
    except (*agent_kit.ERRORS, csv.Error) as exc:
        raise typer.BadParameter(
            "Check both CSV files, nonempty cells, unique key and absence of testos.json."
        ) from exc


def setup(
    project: Path | None = None, connection: Path | None = None, wizard: bool = False
) -> None:
    """Create a reusable connection outside PROJECT. Omit --project for a local CSV demo."""
    try:
        root = directory(connection)
        if not root.exists():
            start(root, project)
        link = operator(root)
        if project and project.resolve() != link.project:
            raise ValueError("Different project")
        hints = [
            name for name in CLIENTS if shutil.which(name) or (Path.home() / ("." + name)).is_dir()
        ]
        info = dict(
            project=str(link.project),
            connection=str(root),
            client_hints=hints,
            snippets=CLIENTS,
            state=link.result()["state"],
            discovery=link.inspect_project(),
        )
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check the project. Use --connection with a fresh private path outside it."
        ) from exc
    if not wizard:
        typer.echo(json.dumps(info))
        return
    typer.echo(
        f"本机项目  {link.project}\n配置目录  {root}\n客户端线索  {', '.join(hints) or '无'}"
    )
    name = typer.prompt(
        "选择客户端 (codex / workbuddy / openclaw)", default=next(iter(hints), "codex")
    ).lower()
    if name not in CLIENTS:
        raise typer.BadParameter("Choose codex, workbuddy or openclaw")
    typer.echo(f"将以下内容合并到客户端的 MCP 配置，保留其他设置。文件为 {root / CLIENTS[name]}")
    typer.echo((root / CLIENTS[name]).read_text(encoding="utf8"))
    if info["state"] in {"NEEDS_APPROVAL", "EXPIRED"}:
        approve(None, connection, None, True)
    elif info["state"] == "COMPLETED":
        typer.echo(json.dumps(link.result()))
        if typer.confirm("修正候选结果后，是否预览复测计划", default=False):
            recheck(connection, None, True)
    elif info["state"] != "AVAILABLE":
        typer.echo("上一次执行状态需要核实，请先检查本地记录。")
        return
    typer.echo("重载客户端后发送这句话")
    typer.echo("请用 TestOS 核对授权并运行一次。说明差异及修复建议，保留原始预期和证据。")


def publish(
    link: Connection, plan: Path | None, retry: bool, pin: str | None, confirm: bool
) -> Row:
    old = link.active()
    previous = None
    parent = None
    if old and old.status()["state"] in {"AVAILABLE", "CLAIMED_UNKNOWN"}:
        raise ValueError("Another attempt is pending")
    if retry:
        if not old or old.result()["state"] != "COMPLETED":
            raise ValueError("No completed run")
        plan = Path(old.ticket["plan"])
        previous = old.folder
        parent = old.result()["receipt"]
    plan = plan.absolute() if plan else link.project / "testos.json"
    if plan.parent != link.project or plan.resolve(strict=True) != plan:
        raise ValueError("Plan outside project")
    ident = fingerprint([link.pin, old.grant if old else None, str(plan), retry])
    folder = link.root / ident
    if pin is None:
        preview = agent_kit.issue(plan, folder, None, previous, parent)
        if not confirm:
            return preview
        typer.echo(
            f"计划  {plan}\n本次仅授权一次，10 分钟内有效。"
            "客户端仅收到项目统计、检查状态、差异位置及凭据摘要。"
        )
        typer.echo(json.dumps(preview, indent=2))
        typer.confirm("确认按以上范围执行一次", default=False, abort=True)
        pin = preview["approval_digest"]
    lock = link.root / "publishing.lock"
    lock.mkdir()
    try:
        current = link.active()
        if (old.grant if old else None) != (current.grant if current else None):
            raise ValueError("Active run changed")
        report = agent_kit.issue(plan, folder, pin, previous, parent, snippets=False)
        pending = link.root / (uuid4().hex + ".pending")
        write(pending, dict(id=ident, grant=fingerprint(read(folder / "grant.json"))))
        pending.replace(link.root / "active.json")
        return dict(report, evidence=str(folder))
    finally:
        lock.rmdir()


def approve(
    plan: Path | None = None,
    connection: Path | None = None,
    approve: str | None = None,
    confirm: bool = False,
) -> None:
    """Preview --plan (default testos.json). Use --confirm to review and authorize once."""
    try:
        typer.echo(json.dumps(publish(operator(connection), plan, False, approve, confirm)))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check setup, plan, active grant and approval. Finish any pending check first."
        ) from exc


def recheck(
    connection: Path | None = None, approve: str | None = None, confirm: bool = False
) -> None:
    """Review a separate retest of the last completed check with its criteria pinned."""
    try:
        typer.echo(json.dumps(publish(operator(connection), None, True, approve, confirm)))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check the prior receipt, unchanged criteria and retest approval."
        ) from exc


def link_serve(connection: Path, pin: str) -> None:
    """Start the stdio server pinned in a generated client profile."""
    try:
        asyncio.run(agent_kit.serve(Connection(directory(connection), pin)))
    except ImportError as exc:
        raise typer.BadParameter("Install testos-cli[mcp]") from exc
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter("Invalid or changed connection") from exc
