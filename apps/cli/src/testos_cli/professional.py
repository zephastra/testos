"""Desktop and read-only MCP adapters for the same project-bound CLI plans."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from . import local_api, local_load, local_plan, local_series, local_verification, ui_tour
from .engine_store import packages
from .load_history import read_measurement
from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]


def inspect(
    root: Path, *, include_signals: bool = False, capture: local_plan.Discovery | None = None
) -> Record:
    """Return counts and optional stack hints. Paths, values and source text stay local."""
    proposal = local_plan.prepare(root, capture=capture)
    inventory = proposal["inventory"]
    signals = dict(
        languages=inventory["languages"],
        module_types=inventory["module_types"],
        tools=inventory["tools"],
        browser_checks="playwright" in inventory["tools"],
        partial="partial_inventory" in proposal["gaps"],
    )
    return dict(
        **({"signals": signals} if include_signals else {}),
        execution="NOT_RUN",
        release="UNDECIDED",
        sources=inventory["source_detected"],
        tests=inventory["tests"],
        rules=inventory["rules"],
        contracts=len(proposal["contracts"]),
        candidate_gets=sum(len(c["steps"]) for c in proposal["contracts"]),
        gaps=proposal["gaps"],
    )


def evidence(root: Path, kind: str, rid: str, sha: str) -> Record:
    if not re.fullmatch("[a-f0-9]{32}", rid) or not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Invalid evidence reference")
    if kind == "browser":
        from .browser_workflow import summary as browser_summary

        return browser_summary(root, rid, sha)
    if kind == "form":
        from .form_workflow import summary

        return summary(root, rid, sha)
    if kind == "verification":
        return local_verification.summary(root, rid, sha)
    if kind == "load":
        result = read_measurement(root, rid, sha)
        allowed = (
            "id",
            "plan",
            "profile",
            "gate",
            "validity",
            "response",
            "performance",
            "requests",
            "p95_ms",
            "failure_rate",
            "rps",
        )
        return dict({k: result[k] for k in allowed if k in result}, release="UNDECIDED")
    if kind != "series":
        raise ValueError("Unknown measurement type")
    folder = home(root) / "series" / rid
    report = read(folder / "report.json")
    scope = read(folder / "plan.json")
    if (
        fingerprint(report) != sha
        or report["series"] != rid
        or fingerprint(scope) != report["approval"]
    ):
        raise ValueError("Series evidence changed")
    reviewed = local_series.review(root, report["parts"], scope["segments"])
    if (
        scope
        != dict(
            format="local-series/1",
            segment=reviewed["plan"],
            segments=reviewed["requested"],
            stop_on_error=True,
        )
        or dict(reviewed, series=rid, approval=fingerprint(scope)) != report
    ):
        raise ValueError("Series mismatch")
    return dict(reviewed, id=rid, plan=report["approval"])


def pinned(root: Path, ref: str) -> tuple[local_verification.Verification, str]:
    if not re.fullmatch("[a-f0-9]{64}", ref):
        raise ValueError("Choose a saved local plan")
    record = read(home(root) / "reviewed-plans" / (ref + ".json"))
    if fingerprint(record) != ref or record["project"] != fingerprint(str(root)):
        raise ValueError("Project or saved plan changed")
    return local_verification.Verification.model_validate(record["plan"]), record["fixture"]


def save(root: Path, text: str, fixture: str) -> Record:
    if len(text.encode()) > 65536 or (fixture and not re.fullmatch("[a-f0-9]{32}", fixture)):
        raise ValueError("Check plan size (64 KiB) and fixture ID")
    try:
        plan = local_verification.Verification.model_validate(local_api.decode(text.encode()))
    except ValidationError as exc:
        loc = ".".join(map(str, exc.errors(include_input=False)[0]["loc"]))
        raise ValueError("请核对同源计划字段 · " + (loc or "UI / API / SQLite")) from None
    spec = plan.load
    local_load.build(
        plan.api.origin + spec.path, spec.contains, "steady", spec.users, spec.seconds, spec.p95_ms
    )
    record = dict(
        project=fingerprint(str(root)), plan=plan.model_dump(mode="json"), fixture=fixture
    )
    ref = fingerprint(record)
    folder = home(root) / "reviewed-plans"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError("Invalid plan location")
    try:
        write(folder / (ref + ".json"), record)
    except FileExistsError:
        pass
    pinned(root, ref)
    return dict(ref=ref, url=plan.api.origin)


def discover(root: Path, req: Record, approved: str) -> Record:
    from testos_gui.tour import Tour

    from .quick_performance import local_path

    origin = req["origin"]
    local_path(origin)
    if "/" in origin.removeprefix("http://"):
        raise ValueError("Provide only the origin")
    tour = Tour(origin=origin, pages=[req["page"]], discover=True, assets=req.get("assets", []))
    browser, executable = local_verification.browser_pin()
    digest = fingerprint(
        dict(project=fingerprint(str(root)), browser=browser, ui=ui_tour.signature(tour, False))
    )
    if not approved:
        return dict(digest=digest, version=browser["version"], scope=tour.model_dump(mode="json"))
    if approved != digest:
        raise ValueError("Review the changed discovery scope")
    folder, _, sha = ui_tour.execute(tour, home(root) / "discovery", "", chromium_path=executable)
    proposal, stats = local_plan.propose_ui(folder, sha, origin)
    return dict(ui=proposal.model_dump(mode="json"), discovery=stats)


def measure(root: Path, req: Record, approved: str) -> Record:
    quick = req["quick"]
    kind, count = quick["profile"], quick["segments"]
    if (
        type(count) is not int
        or not 1 <= count <= 4
        or (count > 1 and kind != "soak")
        or type(quick["p95"]) is not int
        or quick["errors"] != 0
    ):
        raise ValueError("Check the load profile, gates and segment count")
    plan = local_load.build(
        req["url"], quick["contains"], kind, quick["users"], quick["seconds"], quick["p95"] or None
    )
    result = (
        local_series.collect(root, plan, count, approved)
        if count > 1
        else local_load.run(root, plan, kind, approved)
    )
    if not approved:
        return dict(
            digest=result["digest"],
            version="k6 " + result["engine"],
            stages=result["stages"],
            seconds=plan.total_duration_seconds * count,
        )
    if count > 1:
        return observed(root, "series", result["series"], fingerprint(result), approved)
    return observed(root, "load", result["id"], result["sha"], approved)


def observed(root: Path, kind: str, rid: str, sha: str, approved: str) -> Record:
    result = evidence(root, kind, rid, sha)
    if result["plan"] != approved:
        raise ValueError("Result and reviewed plan differ")
    return dict(kind=kind, digest=approved, sha=sha, result=result)


def dispatch(base: Path, req: Record, model: Record | None = None) -> Record:
    """One request per desktop bridge process. Never accept an executable from the renderer."""
    action = req["action"]
    path = req.get("root")
    if not path and (
        action in {"load_preview", "load_run"}
        or (action == "result" and req.get("kind") in ("load", "series"))
    ):
        base.mkdir(exist_ok=True, parents=True)
        path = str(base)
    if not path or not Path(path).is_absolute() or not Path(path).is_dir():
        raise ValueError("请选择本机工程目录")
    root = Path(path).resolve(strict=True)
    if action in ("text_sources", "text_propose") or str(req.get("ref", "")).startswith("text:"):
        from .browser_workflow import dispatch as browser_dispatch

        return browser_dispatch(root, req, model)
    if action in ("form_sources", "form_compile", "form_generate"):
        from testos_contracts.form_shape import Move

        from .form_planner import catalog, generate_plan, prepare

        if req.get("approved") or req.get("url") or req.get("ref"):
            raise ValueError("Drafts cannot grant execution")
        if action == "form_sources":
            return catalog(root)
        if action == "form_generate":
            if set(req) - {
                "action",
                "op",
                "root",
                "profile",
                "generate",
                "records",
                "updates",
                "expected",
                "page_rows",
                "api_rows",
                "rule_revision",
            }:
                raise ValueError("Unexpected draft parameter")
            return generate_plan(
                root,
                req["profile"],
                req["generate"],
                req["records"],
                req["updates"],
                req.get("expected", ""),
                req.get("page_rows", ""),
                req.get("api_rows", ""),
                req.get("rule_revision", 1),
            )[0]
        moves = req["moves"]
        if not isinstance(moves, list) or not 1 <= len(moves) <= 6:
            raise ValueError("Choose 1 to 6 actions")
        return prepare(root, req["profile"], [Move.model_validate(m) for m in moves], bind=True)
    if str(req.get("ref", "")).startswith("form:"):
        from .form_workflow import measure as form_measure
        from .form_workflow import opened

        if action == "open":
            registered = opened(root, req["ref"])
            return dict(plan=registered["plan"], fixture=registered["fixture"]["id"])
        return form_measure(root, req)
    if action == "scan":
        draft = local_plan.prepare(root, req["origin"], req["page"])
        return dict(inventory=draft["inventory"], gaps=draft["gaps"], api=draft["plans"].get("api"))
    if action == "save":
        return save(root, req["text"], req.get("fixture", ""))
    if action == "open":
        plan, fixture = pinned(root, req["ref"])
        return dict(plan=plan.model_dump(mode="json"), fixture=fixture)
    if action == "result":
        from .local_check import git

        row = evidence(root, req["kind"], req["id"], req["sha"])
        available = False
        if req.get("root") and (root / ".git").exists():
            import subprocess

            try:
                top = git(root, "rev-parse", "--show-toplevel").decode().strip()
                available = Path(top).resolve() == root
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
        return dict(row, mcp=available)
    if action not in {
        "discover_preview",
        "discover_run",
        "load_preview",
        "load_run",
        "verify_preview",
        "verify_run",
    }:
        raise ValueError("Unknown operation")
    approved = req.get("approved", "")
    if (action.endswith("_run") and not re.fullmatch("[a-f0-9]{64}", approved)) or (
        action.endswith("_preview") and approved != ""
    ):
        raise ValueError("Review the exact plan before running")
    if action.startswith("discover_"):
        return discover(root, req, approved)
    engine = packages(base / "engines" / "k6", {"engine": "k6", "action": "engine_list"})
    if engine.get("active"):
        if not engine.get("executable"):
            raise ValueError("k6 checksum mismatch")
        os.environ["K6_BIN"] = engine["executable"]
    if action.startswith("load_"):
        return measure(root, req, approved)
    plan, fixture = pinned(root, req["ref"])
    if plan.api.origin != req["url"]:
        raise ValueError("Changed project or origin")
    result = local_verification.verify(root, plan, approved, fixture=fixture)
    if not approved:
        return dict(
            digest=result["digest"],
            version="Chromium "
            + result["scope"]["browser"]["version"]
            + " · k6 "
            + result["load_preview"]["engine"],
            scope=result["scope"]["plan"],
            fixture=fixture,
        )
    return observed(root, "verification", result["id"], result["sha"], approved)
