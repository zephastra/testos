"""Pinned local UI tours. Explicit opt-in for any real page and remote diagnosis."""

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import typer
from testos_evidence import FileSystemEvidenceStore
from testos_gui.tour import Tour, fixtures, run_tour
from testos_kernel.ui_review import RULESET, review

from .agent_hook import digest, read
from .ui_report import (
    accessibility_summary,
    compare,
    fingerprint,
    render,
    validate_previous,
    validate_replay,
)

Record = dict[str, Any]


def diagnosis_request(findings: list[Record]) -> Record:
    items = []
    for f in findings[:24]:
        engine, view, theme, _ = f["key"].split("-")
        items.append(dict(engine=engine, view=view, theme=theme, rule=f["rule"], value=f["value"]))
    return {"items": items}


def diagnose(findings: list[Record]) -> Record:
    url = os.getenv("TESTOS_API_URL", "http://localhost:8000").rstrip("/")
    token = os.getenv("TESTOS_ACCESS_TOKEN")
    parts = urlsplit(url)
    if (
        not token
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or not (
            parts.scheme == "https"
            or (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1"))
        )
    ):
        raise ValueError("需要有效的 TestOS 地址和登录凭据")
    payload = diagnosis_request(findings)
    typer.echo(f"{url} /ai/ui/diagnose · {json.dumps(payload)}")
    if not typer.confirm("仅发送以上规则指标供一次模型诊断？"):
        return {"status": "skipped"}
    with httpx.Client(timeout=90, trust_env=False) as client:
        value: Record = (
            client.post(
                url + "/ai/ui/diagnose", json=payload, headers={"Authorization": "Bearer " + token}
            )
            .raise_for_status()
            .json()
        )
        return value


def pin_map(plan: Tour) -> tuple[Tour, str | None]:
    if not plan.explore:
        return plan, None
    from .local_verification import browser_pin

    engine, executable = browser_pin()
    runtime = digest(engine)
    if plan.runtime and runtime != plan.runtime:
        raise ValueError("Browser changed. Review a new discovery plan")
    return Tour.model_validate(dict(plan.model_dump(), runtime=runtime)), executable


def signature(plan: Tour, sample: bool) -> str:
    return digest(
        {"scope": "sample" if sample else "loopback", "rules": RULESET, "plan": plan.model_dump()}
    )


def evaluate_replay(old: Record, now: Record) -> str:
    if old["plan_hash"] != now["plan_hash"] or old["status"] != "REVIEW":
        return "NOT_COMPARABLE"

    def shapes(data: Record) -> list[Any]:
        return [
            (
                r["profile"],
                r.get("engine_version"),
                r.get("os"),
                r.get("viewport"),
                [
                    (
                        n["key"],
                        n["state"].get("items"),
                        [c["id"] for c in n["state"].get("checks", [])],
                    )
                    for n in r["nodes"]
                ],
            )
            for r in data["runs"]
        ]

    if now["gaps"] or shapes(old) != shapes(now):
        return "NOT_COMPARABLE"
    if now["findings"]:
        return "REVIEW"
    if any(f["rule"] == "UI-015" for f in old["findings"]) and not now.get("baseline"):
        return "NOT_COMPARABLE"
    return "NOT_REPRODUCED_IN_SCOPE"


def execute(
    plan: Tour,
    root: Path,
    sample: str,
    baseline: Path | None = None,
    baseline_sha: str = "",
    previous: Record | None = None,
    ai: bool = False,
    *,
    chromium_path: str | None = None,
    allow_session: bool = False,
) -> tuple[Path, Record, str]:
    if plan.session and (not allow_session or sample or ai):
        raise ValueError("Isolated test session requires approval")
    if plan.explore:
        current, executable = pin_map(plan)
        if plan != current or (chromium_path and chromium_path != executable):
            raise ValueError("Unpinned exploration")
        chromium_path = executable
    plan_hash = signature(plan, bool(sample))
    approved = None
    if baseline:
        approved = validate_previous(baseline, baseline_sha, plan_hash)
        if (
            approved["status"] != "OBSERVED"
            or not plan.pixels
            or plan.data_revision == "unspecified"
        ):
            raise ValueError("基线需无告警、无缺口、已启用截图并声明数据版本")
    if previous and (
        previous["plan_hash"] != plan_hash or previous.get("baseline") != baseline_sha
    ):
        raise ValueError("复测必须使用相同计划与视觉基线")
    mock = fixtures(sample == "broken") if sample else None
    runs, images = asyncio.run(
        run_tour(plan, mock, chromium_path=chromium_path, allow_session=True)
        if plan.session
        else run_tour(plan, mock, chromium_path=chromium_path)
        if chromium_path
        else run_tour(plan, mock)
    )
    for run in runs:
        for node in run["nodes"]:
            key = node["key"]
            if key in images:
                node["sha256"] = fingerprint(images[key])
            elif plan.pixels:
                node["gaps"].append("no_image")
    if approved and baseline:
        compare(runs, approved, baseline, images)
    run_id = "tour-" + uuid4().hex
    data = {
        **review(runs, len(plan.pages)),
        "run_id": run_id,
        "plan_hash": plan_hash,
        "sample": sample,
        "baseline": baseline_sha,
        "runs": runs,
    }
    if previous:
        data.update(original=previous["run_id"], retest=evaluate_replay(previous, data))
        if data["retest"] == "NOT_COMPARABLE":
            data["status"] = "INCOMPLETE"
            data["gaps"].append({"key": "retest", "reason": "original_scope_not_comparable"})
    store = FileSystemEvidenceStore(root)
    folder = root / run_id
    artifacts = []

    def add(name: str, payload: bytes, kind: str = "report") -> None:
        artifacts.append(
            store.write_bytes(run_id, name, payload, kind=kind).model_dump(mode="json")
        )

    for key, image in images.items():
        add(key + ".png", image, "screenshot")
    add("plan.json", plan.model_dump_json(indent=2).encode(), "scenario")
    if ai and data["findings"]:
        try:
            data["diagnosis"] = diagnose(data["findings"])
        except (ValueError, httpx.HTTPError, EOFError):
            data["diagnosis"] = {"status": "unavailable"}
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode()
    sha = fingerprint(payload)
    add("tour.json", payload)
    add("report.html", render(data).encode())
    # No page text, model output or executable shell fragments in the handoff.
    feedback = {
        "run_id": run_id,
        "plan_hash": plan_hash,
        "report_sha256": sha,
        "status": data["status"],
        "observations": data["findings"],
        **({"map": data["state_map"]["counts"]} if "state_map" in data else {}),
        "failed_checks": [
            {
                "profile_page": node["key"],
                "approved_action": c["id"],
                "kind": c["kind"],
                "expected": c.get("expected", {"opened": True, "closed": True}),
                "actual": c.get("actual", {"opened": c.get("opened"), "closed": c.get("closed")}),
                "fresh_state": node["state"].get("fresh_state"),
            }
            for run in runs
            for node in run["nodes"]
            for c in node["state"].get("checks", [])
            if c["result"] == "FAIL"
        ],
        "scope": "Only repair the application. Keep approved tests and baseline fixed.",
        "signal": "Write this report_sha256 to retest.request after the fix.",
    }
    if plan.axe:
        feedback["accessibility"] = accessibility_summary(data)
    add("agent.json", json.dumps(feedback, indent=2).encode())
    store.write_text(run_id, "manifest.json", json.dumps(artifacts, indent=2), kind="report")
    return folder, data, sha


def wait_for_signal(folder: Path, sha: str, seconds: int) -> bool:
    deadline = time.monotonic() + seconds
    path = folder / "retest.request"
    while time.monotonic() < deadline:
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 128:
            if path.read_bytes().strip() == sha.encode():
                return True
        time.sleep(0.5)
    return False


def ui_tour(
    plan_file: Path | None = typer.Option(None, "--plan"),
    explore: str = typer.Option("", "--explore", help="Preview a local state map from one URL"),
    accessibility: bool = typer.Option(
        False, "--accessibility", help="Include local axe checks in a new --explore plan"
    ),
    approve: str = typer.Option("", "--approve"),
    sample: str = typer.Option("", "--sample"),
    matrix: bool = typer.Option(False, "--matrix"),
    evidence_dir: Path = typer.Option(Path("artifacts"), "--evidence-dir"),
    baseline: Path | None = typer.Option(None, "--baseline"),
    baseline_sha: str = typer.Option("", "--baseline-sha"),
    replay: Path | None = typer.Option(None, "--replay"),
    replay_sha: str = typer.Option("", "--replay-sha"),
    ai: bool = typer.Option(False, "--diagnose"),
    watch: int = typer.Option(0, "--watch", min=0, max=600),
    test_session: bool = typer.Option(
        False, "--test-session", help="Allow an isolated, approved test role"
    ),
) -> None:
    """Preview a local UI plan, approve its hash, or use --sample clean|broken|fixed."""
    if accessibility and not explore:
        raise typer.BadParameter("Use --accessibility with --explore. Saved plans specify axe.")
    if (
        sum(map(bool, (plan_file, sample, explore))) != 1
        or sample not in ("", "broken", "clean", "fixed")
        or matrix
        and not sample
        or bool(baseline) != bool(baseline_sha)
        or bool(replay) != bool(replay_sha)
        or watch
        and sample
    ):
        raise typer.BadParameter("Check plan/explore/sample, matrix and baseline/replay SHA")
    try:
        if explore:
            from .ui_client import prepare

            initial, _ = prepare(dict(url=explore, explore="state-v1", action="discover"))
            plan, _ = pin_map(initial.model_copy(update={"axe": accessibility}))
        elif plan_file:
            plan, _ = pin_map(Tour.model_validate(read(plan_file)))
        else:
            plan = Tour.model_validate(
                {
                    "origin": "http://127.0.0.1",
                    "pages": ["/", "/orders"],
                    "toggles": [{"path": "/orders", "test_id": "filters"}],
                    "engines": ["chromium", "firefox", "webkit"] if matrix else ["chromium"],
                    "views": ["desktop", "mobile"],
                    "themes": ["light", "dark"],
                    "pixels": True,
                    "axe": matrix,
                    "data_revision": "orders-v1",
                }
            )
        sha = signature(plan, bool(sample))
        if plan.session and (watch or ai):
            raise ValueError("Role sessions cannot use watch or remote diagnosis")
        if not sample and not approve:
            typer.echo(plan.model_dump_json(indent=2))
            if plan.session:
                typer.echo("仅隔离测试适配器，GET /__testos__/session 需 --test-session")
            typer.echo("仅可信隔离站点。确认所有 GET、操作、截图和预算后使用 --approve " + sha)
            return
        if not sample and sha != approve:
            raise ValueError("计划审批摘要不符")
        if bool(plan.session) != test_session:
            raise ValueError("Mismatch between plan and --test-session")
        original = validate_replay(replay, replay_sha, sha) if replay else None
        for attempt in range(2):
            folder, data, report_sha = execute(
                plan,
                evidence_dir,
                sample,
                baseline,
                baseline_sha,
                original,
                ai and not attempt,
                allow_session=test_session,
            )
            typer.echo(
                f"{data['status']} {data.get('retest', '')} {(folder / 'report.html').resolve()}"
            )
            typer.echo(f"SHA256 {report_sha}")
            if "state_map" in data:
                typer.echo(json.dumps(data["state_map"]["counts"]))
            if plan.axe and explore:
                typer.echo(json.dumps({"accessibility": accessibility_summary(data)}))
            if attempt or not watch or data["status"] != "REVIEW":
                break
            typer.echo("等待外部 Agent 写入 retest.request，最多自动复测一次")
            if not wait_for_signal(folder, report_sha, watch):
                typer.echo("未收到匹配的修复信号，保留原结论")
                break
            original = validate_replay(folder, report_sha, sha)
        if data.get("retest") == "NOT_COMPARABLE":
            raise typer.Exit(2)
        raise typer.Exit({"OBSERVED": 0, "REVIEW": 1, "INCOMPLETE": 2}[data["status"]])
    except (ValueError, TypeError, KeyError, OSError, ImportError) as exc:
        typer.echo(f"无法执行：请核对计划、依赖和证据摘要 ({type(exc).__name__})", err=True)
        raise typer.Exit(2) from exc
