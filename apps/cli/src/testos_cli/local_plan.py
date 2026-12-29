"""Read-only onboarding. Derive editable plans, never execution authority."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

import typer
from testos_gui.tour import Tour

from . import local_api, ui_tour
from .local_verification import Verification
from .project_scan import fingerprint, scan
from .quick_performance import local_path
from .ui_map import reversible
from .ui_report import validate_replay

Record = dict[str, Any]


@dataclass
class Discovery:
    """Private outputs of one inventory pass. Never a cache across requests or approvals."""

    files: dict[str, bytes] = field(default_factory=dict, repr=False)
    specs: list[Path] = field(default_factory=list, repr=False)
    truncated: bool = False


def document(path: Path) -> Record:
    if (
        not path.is_file()
        or path.is_symlink()
        or path.stat().st_size > 2**20
        or path.stat().st_nlink != 1
    ):
        raise ValueError("Expected one small, regular JSON file")
    return local_api.decode(path.read_bytes())


def propose_ui(folder: Path, sha: str, origin: str) -> tuple[Tour, Record]:
    """Keep only reversible fields. Never add suggested paths or dynamic rules implicitly."""
    initial = Tour.model_validate(document(folder / "plan.json"))
    if initial.origin != origin or not initial.discover or initial.toggles:
        raise ValueError("Use discovery from the same reviewed origin")
    old = validate_replay(folder, sha, ui_tour.signature(initial, False))
    if old["sample"] or len(old["runs"]) != 1:
        raise ValueError("Select a single local discovery profile")
    actions: list[Record] = []
    eligible = 0
    dynamic = []
    assets = set()
    for node in old["runs"][0]["nodes"]:
        path = initial.pages[node["page"]]
        state = node["state"]
        assets.update(state.get("suggested_assets", []))
        dynamic.extend(state.get("dynamic_candidates", []))
        if node["navigation"] != "loaded" or node["gaps"]:
            continue
        candidates = reversible(state, path)
        eligible += len(candidates)
        if candidates and len(actions) < 10:
            actions.append(candidates[0])
    if old["gaps"]:
        actions = []
    updated = Tour.model_validate(
        dict(
            initial.model_dump(),
            toggles=actions,
            discover=not actions,
            pixels=bool(actions) or initial.pixels,
        )
    )
    return updated, dict(
        actions=len(actions),
        eligible=eligible,
        omitted=eligible - len(actions),
        kinds=sorted({item["kind"] for item in actions}),
        suggested_assets=sorted(assets),
        dynamic_candidates=dynamic,
        gaps=len(old["gaps"]),
        source_sha=sha,
    )


def prepare(
    root: Path,
    origin: str = "",
    page: str = "/",
    *,
    tour: Path | None = None,
    sha: str = "",
    checks: Path | None = None,
    spec: Path | None = None,
    api_file: Path | None = None,
    capture: Discovery | None = None,
) -> Record:
    if bool(tour) != bool(sha) or (not origin and (tour or page != "/" or checks)):
        raise ValueError("Supply an explicit origin and both discovery pins")
    if origin:
        local_path(origin)
        if "/" in origin.removeprefix("http://"):
            raise ValueError("Origin cannot contain a path")
    if tour and page != "/":
        raise ValueError("Discovery already fixes the page list")
    if api_file and (not origin or spec):
        raise ValueError("Provide a reviewed API plan and one explicit local origin")
    specs: list[Path] = capture.specs if capture else []
    signals = scan(
        root,
        inventory=capture.files if capture else None,
        openapi=None if api_file or spec else specs,
    )
    if capture is not None:
        capture.truncated = bool(signals["truncated"])
    gaps = []
    if signals["truncated"] or signals["skipped"]:
        gaps.append("partial_inventory")
    proposals = []
    plans: dict[str, Record] = {}
    if spec:
        specs = [spec]
    if len(specs) > 4:
        gaps.append("spec_limit")
    for path in specs[:4]:
        try:
            raw = document(path)
            draft = local_api.draft(raw)
            proposals.append(
                dict(
                    source=fingerprint(raw),
                    steps=draft["steps"][:8],
                    omitted=max(0, len(draft["steps"]) - 8),
                    gaps=len(draft["gaps"]),
                )
            )
        except (ValueError, KeyError, TypeError, RecursionError, OSError):
            gaps.append("unsupported_spec")
    if api_file:
        api = local_api.ApiPlan.model_validate(document(api_file))
        if api.origin != origin:
            raise ValueError("Different API origin")
        plans["api"] = api.model_dump(mode="json")
    elif len(specs) > 1:
        gaps.append("select_one_spec")
    elif not proposals or not proposals[0]["steps"]:
        gaps.append("supply_reviewed_api_steps")
    elif origin:
        api = local_api.ApiPlan.model_validate(dict(origin=origin, steps=proposals[0]["steps"]))
        plans["api"] = api.model_dump(mode="json")
    if any(entry["gaps"] or entry["omitted"] for entry in proposals):
        gaps.append("partial_api_scope")
    discovery: Record = {}
    if origin:
        if tour:
            ui, discovery = propose_ui(tour, sha, origin)
        else:
            ui = Tour(origin=origin, pages=[page], discover=True)
        plans["ui"] = ui.model_dump(mode="json")
        if not ui.toggles:
            gaps.append("review_ui_scope" if tour else "discover_controls")
    else:
        gaps.append("supply_loopback_origin")
    if checks:
        extra = document(checks)
        if not {"load", "unchanged"} <= set(extra) or set(extra) & {"ui", "api", "version"}:
            raise ValueError("Provide separate load and database checks")
        if "api" in plans and plans["ui"]["toggles"]:
            combined = Verification.model_validate(dict(**plans, **extra))
            plans["verify"] = combined.model_dump(mode="json")
        else:
            gaps.append("cannot_assemble_verification")
    else:
        gaps.append("supply_load_and_database_checks_for_combined_plan")
    return dict(
        status="DRAFT",
        release="UNDECIDED",
        execution="NOT_RUN",
        inventory=dict(
            snapshot=signals["snapshot"],
            languages=signals["languages"],
            module_types=sorted(set(signals["modules"].values())),
            source_detected=bool(signals["languages"]),
            tools=signals["tools"],
            files=signals["files"],
            tests=len(signals["tests"]),
            rules=len(signals["rules"]),
            skipped=signals["skipped"],
        ),
        contracts=proposals,
        discovery=discovery,
        plans=plans,
        gaps=gaps,
        next={
            k: {
                "ui": "ui-tour --plan ui.json",
                "api": "api-check api.json",
                "verify": "verify-local verify.json",
            }[k]
            for k in plans
        },
        review="Review origin, public paths, screenshots and checks before approval.",
    )


def plan_local(
    project: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    origin: str = typer.Option(""),
    page: str = typer.Option("/"),
    spec: Path | None = typer.Option(None, "--openapi"),
    api_file: Path | None = typer.Option(
        None, "--api", help="Use reviewed GET checks instead of OpenAPI discovery."
    ),
    tour: Path | None = typer.Option(None, "--tour"),
    sha: str = typer.Option("", "--tour-sha"),
    checks: Path | None = typer.Option(None),
    out: Path | None = typer.Option(None, help="New directory for editable JSON drafts."),
) -> None:
    """Propose reviewable local tests from project inventory, OpenAPI and a pinned UI tour."""
    try:
        data = prepare(
            project, origin, page, spec=spec, api_file=api_file, tour=tour, sha=sha, checks=checks
        )
        if out:
            out.mkdir(exist_ok=False)
            for name, plan in data["plans"].items():
                with (out / f"{name}.json").open("x", encoding="utf8") as stream:
                    json.dump(plan, stream, indent=2)
        typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
    except (ValueError, OSError, TypeError, IndexError, KeyError, RecursionError) as exc:
        typer.echo(
            f"INCONCLUSIVE: check scope, JSON, discovery and output ({type(exc).__name__})",
            err=True,
        )
        raise typer.Exit(2) from exc
