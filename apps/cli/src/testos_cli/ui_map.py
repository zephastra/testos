"""Review a pinned UI archive offline and propose an editable, unapproved follow-up."""

import json
import re
from pathlib import Path
from typing import Annotated, Any

import typer
from testos_contracts.ui_state import AccessibilityObservation
from testos_gui.affordance import KINDS, confirmed_effect
from testos_gui.dependencies import complete_cases, verify_path
from testos_gui.exercises import CommandExercise, Exercise
from testos_gui.tour import ROUTE, STATIC_KINDS, Tour, static_kind
from testos_gui.view_context import ViewContext
from testos_kernel.ui_explore import view_changes
from testos_kernel.ui_map import check_observations, compare_maps
from testos_kernel.ui_review import review

from .ui_report import accessibility_summary, validate_replay
from .ui_tour import signature

Record = dict[str, Any]


def load_map(folder: Path, sha: str) -> tuple[Tour, Record]:
    if (
        folder.is_symlink()
        or folder.is_junction()
        or not re.fullmatch(r"(tour-)?[a-f0-9]{32}", folder.name)
        or not re.fullmatch(r"[a-f0-9]{64}", sha)
    ):
        raise ValueError("Invalid run")
    for name, limit in (("plan.json", 1_000_000), ("tour.json", 64_000_000)):
        file = folder / name
        if not file.is_file() or file.is_symlink() or file.stat().st_size > limit:
            raise ValueError("Missing or oversized evidence")
    plan = Tour.model_validate_json((folder / "plan.json").read_bytes())
    if not plan.explore or not plan.runtime:
        raise ValueError("Expected a pinned state-v1 plan")
    data = validate_replay(folder, sha, signature(plan, False))
    if data["run_id"] != folder.name or data["sample"] or not data["runs"]:
        raise ValueError("Invalid origin")
    expected = {f"chromium-{v}-{t}" for v in plan.views for t in plan.themes}
    for run in data["runs"]:
        expected.remove(run["profile"])
        visited = set()
        session = run.get("session")
        if plan.session and not run.get("unavailable"):
            if (
                not isinstance(session, dict)
                or session.get("role") != plan.session.role
                or session.get("routes", len(plan.session.routes)) != len(plan.session.routes)
                or type(session.get("documents")) is not int
                or type(session.get("opened")) is not bool
                or session["documents"] < 0
                or session["documents"] > 2 * len(run["nodes"])
                or (
                    not session.get("failure")
                    and (
                        not session["opened"]
                        or session["documents"]
                        != sum(1 + int("fresh_state" in n["state"]) for n in run["nodes"])
                    )
                )
                or (not session["opened"] and (run["nodes"] or session["documents"]))
            ):
                raise ValueError("Missing or inconsistent role evidence")
        elif session is not None:
            raise ValueError("Unexpected role evidence")
        for n in run["nodes"]:
            page = n["page"]
            if (
                type(page) is not int
                or not 0 <= page < len(plan.pages)
                or page in visited
                or n["key"] != f"{run['profile']}-p{page}"
            ):
                raise ValueError("Invalid page")
            visited.add(page)
            ops = [op for op in plan.toggles if op.path == plan.pages[page]]
            commands = [op for op in ops if isinstance(op, CommandExercise)]
            checks = n["state"].get("checks", [])
            # A stopped gesture leaves a placeholder in the archive, never an action receipt.
            attempted = any(
                c.get("executed") is not False or c.get("result") != "UNTESTED" for c in checks
            )
            if plan.axe and ("axe" in n["state"] or not n["gaps"] or attempted):
                observed = AccessibilityObservation.model_validate(n["state"].get("axe"))
                if observed.incomplete and "axe_incomplete" not in n["gaps"]:
                    raise ValueError("Missing accessibility gap")
                if any(i >= len(n["state"]["items"]) for i in observed.label_controls or []):
                    raise ValueError("Label outside control inventory")
                if (
                    plan.label_guard is not None
                    and (
                        observed.label_controls is None
                        or (ops[0].ordinal in observed.label_controls) != plan.label_guard
                    )
                    and (attempted or "label_observation_changed" not in n["gaps"])
                ):
                    raise ValueError("Label observation changed before the action")
            if "view_context" in n["state"]:
                view = ViewContext.model_validate(n["state"]["view_context"])
                if not plan.view_context or (
                    plan.view_guard
                    and plan.view_guard != view.signature()
                    and (checks or not n["gaps"])
                ):
                    raise ValueError("View evidence outside the approved scope")
            elif plan.view_context and (checks or not n["gaps"]):
                raise ValueError("Missing view observations")
            if "menu_icons" in n["state"] and not plan.icon_menus:
                raise ValueError("Unexpected menu discovery")
            if commands and not checks and not n["gaps"]:
                raise ValueError("Missing command observation")
            for check in checks:
                goal = check.get("expected", {})
                if check["result"] == "PASS" and not complete_cases(check["kind"], check):
                    raise ValueError("Missing native field evidence")
                if plan.chain is not None and check.get("result") == "PASS":
                    if (
                        len(ops) != 1
                        or len(checks) != 1
                        or not isinstance(ops[0], Exercise)
                        or check["before"] != plan.guard
                        or check["kind"] != ops[0].kind
                        or check.get("ordinal") != ops[0].ordinal
                        or ops[0].digest not in n["state"].get("fresh_candidates", [])
                    ):
                        raise ValueError("Invalid prerequisite scope")
                    verify_path(ops[0], plan.chain, check)
                    if check["kind"] == "icon_menu":
                        matches = [
                            icon["links"]
                            for icon in n["state"].get("menu_icons", [])
                            if (icon["index"], icon["digest"]) == (ops[0].ordinal, ops[0].digest)
                        ]
                        if len(matches) != 1 or not set(check["actual"]["visible_links"]) <= set(
                            matches[0]
                        ):
                            raise ValueError("Menu links outside the observed group")
                if plan.chain is None and "trail" in check:
                    raise ValueError("Unapproved dependency trail")
                if check.get("result") == "PASS" and (
                    check.get("kind") in KINDS
                    or any(isinstance(o, Exercise) and o.kind in KINDS for o in ops)
                ):
                    if (
                        len(ops) != 1
                        or len(checks) != 1
                        or not isinstance(ops[0], Exercise)
                        or check.get("kind") != ops[0].kind
                        or check.get("ordinal") != ops[0].ordinal
                        or check.get("executed") is not True
                        or check.get("before") != plan.guard
                        or ops[0].digest not in n["state"].get("fresh_candidates", [])
                        or not confirmed_effect(check, plan.landing, plan.cycles, ops[0])
                    ):
                        raise ValueError("Incomplete gesture evidence")
                if commands and check["result"] != "UNTESTED":
                    op = commands[0]
                    if (
                        len(checks) != 1
                        or check["id"] != 0
                        or check.get("ordinal") != op.ordinal
                        or check.get("kind") != "select"
                        or goal.get("state") != "command"
                        or goal.get("effect") != op.effect.model_dump()
                    ):
                        raise ValueError("Command evidence does not match the approved plan")
                elif not commands and ("effect" in goal or goal.get("state") == "command"):
                    raise ValueError("Unexpected command evidence")
            if plan.session and (
                not set(n["state"].get("suggested_pages", [])) <= set(plan.session.routes)
                or n["state"].get("suggested_assets")
            ):
                raise ValueError("Out of scope discovery")
            if plan.pixels and "sha256" not in n and "no_image" not in n["gaps"]:
                raise ValueError("Unaccounted image")
        if sorted(set(range(len(plan.pages))) - visited) != run["unreached"]:
            raise ValueError("Missing coverage")
    check_observations(data)
    checked = review(data["runs"], len(plan.pages))
    if (
        expected
        or data["status"] != ("INCOMPLETE" if data["gaps"] else checked["status"])
        or any(type(n) is not int or n < 0 for n in data["coverage"].values())
        or data["coverage"] != checked["coverage"]
        or checked["findings"] != data["findings"]
        or any(g not in data["gaps"] for g in checked["gaps"])
    ):
        raise ValueError("Incomplete map")
    return plan, data


def asset_suggestions(data: Record) -> list[str]:
    paths: set[str] = set()
    for run in data["runs"]:
        for node in run["nodes"]:
            state = node["state"]
            blocked = node.get("blocked_resources", {}).get("blocked_path", {})
            candidates = state.get("static_candidates", {})
            if not isinstance(candidates, dict) or not isinstance(blocked, dict):
                raise ValueError("Malformed resource observations")
            for path, kind in candidates.items():
                if (
                    isinstance(path, str)
                    and isinstance(kind, str)
                    and static_kind(path, kind)
                    and path in state.get("suggested_assets", [])
                    and blocked.get(kind, 0) > 0
                    and "blocked_path" in node["gaps"]
                ):
                    paths.add(path)
    return sorted(paths)


def inventory(data: Record) -> Record:
    """Partial pages still contain observations. Never count a failed load as a clean view."""
    nodes = [n for run in data["runs"] for n in run["nodes"]]
    incomplete = {n["key"] for n in nodes if n["gaps"] or n["navigation"] != "loaded"}
    counts: Record = dict(
        loaded_without_gaps=sum(n["key"] not in incomplete for n in nodes),
        findings_on_incomplete_views=sum(x["key"] in incomplete for x in data["findings"]),
        suggested_static_files=len(asset_suggestions(data)),
        inventory_views=0,
    )
    for node in nodes:
        raw = node["state"].get("inventory")
        if raw is None:
            continue
        for key in ("buttons", "forms", "canvases"):
            value = raw[key]
            if type(value) is not int or not 0 <= value < 2**31:
                raise ValueError("Invalid page inventory")
            counts[key] = counts.get(key, 0) + value
        counts["inventory_views"] += 1
    if any(r.get("session") for r in data["runs"]):
        counts["outside_role_links"] = sum(n["state"].get("outside_role_count", 0) for n in nodes)
        counts["session_documents"] = sum(r["session"]["documents"] for r in data["runs"])
        if all("routes" in r["session"] for r in data["runs"]):
            counts["role_routes"] = sum(r["session"]["routes"] for r in data["runs"])
            counts["unvisited_role_routes"] = counts["role_routes"] - sum(
                n["navigation"] == "loaded" for n in nodes
            )
    return counts


def summary(data: Record, *, accessibility: bool = False) -> Record:
    """Expose counts and bounded, anonymous observations from a checked archive."""
    result = review(data["runs"], data["coverage"]["registered"] // len(data["runs"]))
    if result["coverage"] != data["coverage"] or result["findings"] != data["findings"]:
        raise ValueError("Coverage inconsistent")
    counts = result["state_map"]["counts"]
    return dict(
        protocol="ui.map/1",
        coverage=result["coverage"],
        map=counts,
        inventory=inventory(data),
        **({"accessibility": accessibility_summary(data)} if accessibility else {}),
        gaps=max(len(data["gaps"]), len(result["gaps"])),
        findings=len(result["findings"]),
        scope="registered views only",
        release="UNDECIDED",
        status="INCOMPLETE" if data["gaps"] else result["status"],
    )


def changes(plan: Tour, data: Record, old: Tour, previous: Record) -> Record:
    def environment(report: Record) -> list[Any]:
        return [
            (r["profile"], r.get("engine_version"), r.get("viewport"), r.get("os"))
            for r in report["runs"]
        ]

    if plan.model_dump(exclude={"discover", "toggles"}) != old.model_dump(
        exclude={"discover", "toggles"}
    ) or environment(data) != environment(previous):
        raise ValueError("Different data, environment or traversal scope")
    return compare_maps(previous, data)


def reversible(info: Record, path: str) -> list[Record]:
    """Select observed, single-use checks. Scheduling limits stay with the caller."""
    eligible = []
    for raw in info.get("candidates", []):
        op = json.loads(raw)
        if (
            op.get("kind")
            not in {
                "radio",
                "date",
                "time",
                "length",
                "stepped",
                "pattern",
                "number",
                "range",
                "tab",
                "text",
                "search",
                "textarea",
                "email",
                "checkbox",
                "select",
            }
            or op.get("path") != path
            or op.get("expect") != "restore"
            or op.get("repeat") != 1
        ):
            continue
        eligible.append(op)
    return eligible


def propose(
    plan: Tour,
    data: Record,
    mode: str,
    delta: Record | None = None,
    *,
    include_pages: list[str] | None = None,
) -> tuple[Tour, Record]:
    if not plan.discover or plan.toggles or len(data["runs"]) != 1:
        raise ValueError("Use one discovery profile with no interactions")
    if include_pages is not None and (
        mode != "pages"
        or not 1 <= len(include_pages) <= 128
        or any(len(path) > 160 or not ROUTE.fullmatch(path) for path in include_pages)
    ):
        raise ValueError("Use simple paths to narrow a pages draft")
    if mode == "assets":
        # No network, no implicit approval, and no interactions in this new discovery plan.
        if (
            plan.session
            or not data["gaps"]
            or any(g["reason"] not in ("blocked_path", "blocked_origin") for g in data["gaps"])
        ):
            raise ValueError("Only resource discovery gaps are eligible")
        candidates = [p for p in asset_suggestions(data) if p not in plan.pages + plan.assets]
        extra = candidates[: 80 - len(plan.assets)]
        if not extra:
            raise ValueError("No eligible observed static assets")
        draft = Tour.model_validate(dict(plan.model_dump(), assets=plan.assets + extra))
        return draft, dict(
            execution="NOT_RUN",
            scope="DRAFT",
            mode=mode,
            new_assets=len(extra),
            checks=0,
            omitted_by_budget=len(candidates) - len(extra),
        )
    if mode not in ("pages", "checks", "changed") or (mode == "changed" and not delta):
        raise ValueError("Expected assets, pages, checks or changed with a prior map")
    if data["gaps"] or data["status"] == "INCOMPLETE":
        raise ValueError("Review discovery gaps first")
    pages = plan.pages.copy()
    filtered = 0
    static_extensions = set().union(*STATIC_KINDS.values())
    actions: list[Record] = []
    seen: set[str] = set()
    omitted = 0
    for node in data["runs"][0]["nodes"]:
        info = node["state"]
        if mode == "pages":
            for path in info.get("suggested_pages", []):
                if path in seen or path in pages or path in plan.assets:
                    continue
                seen.add(path)
                # Restrict observed links before applying the limit. Never add unseen pages.
                if (
                    (plan.session is not None and path not in plan.session.routes)
                    or (include_pages is not None and path not in include_pages)
                    or Path(path).suffix.lower() in static_extensions
                ):
                    filtered += 1
                    continue
                if len(pages) < plan.max_pages and node["depth"] < plan.depth:
                    pages.append(path)
                else:
                    omitted += 1
            continue
        if (
            mode == "changed"
            and delta
            and node["key"] not in (delta["changed"] + delta["new"] + delta["prior_failures"])
        ):
            continue
        count = 0
        for op in reversible(info, plan.pages[node["page"]]):
            if count < 10 and len(actions) < 120:
                actions.append(op)
                count += 1
            else:
                omitted += 1
    draft = Tour.model_validate(dict(plan.model_dump(), pages=pages, toggles=actions))
    if draft == plan:
        raise ValueError("No new eligible paths or reversible checks")
    return draft, dict(
        execution="NOT_RUN",
        scope="DRAFT",
        mode=mode,
        new_paths=len(pages) - len(plan.pages),
        checks=len(actions),
        omitted_by_budget=omitted,
        **({"filtered": filtered} if mode == "pages" else {}),
    )


def command_draft(plan: Tour, data: Record, request: Record) -> tuple[Tour, Record]:
    """Only the operator supplies the expected effect. Preserve the original check."""
    from testos_contracts.ui_state import SelectEffect

    if set(request) != {"path", "test_id", "effect"} or len(data["runs"]) != 1 or data["gaps"]:
        raise ValueError("Expected one complete profile and an independent rule")
    effect = SelectEffect.model_validate(request["effect"])
    path = request["path"]
    test_id = request["test_id"]
    sources = [op for op in plan.toggles if op.path == path]
    for node in data["runs"][0]["nodes"]:
        if plan.pages[node["page"]] != path or node["state"].get("fresh_state") is not True:
            continue
        for check in node["state"]["checks"]:
            if (
                check["kind"] != "select"
                or check["result"] != "FAIL"
                or not check["executed"]
                or check.get("expected", {}).get("state") != "restore"
                or check.get("actual", {}).get("changed") is not False
                or check["actual"].get("restored") is not True
                or not check.get("control_delta")
                or check["control_delta"] < 1
            ):
                continue
            pos = check["id"]
            if type(pos) is not int or not 0 <= pos < len(sources):
                raise ValueError("Unknown control")
            op = sources[pos]
            if (
                isinstance(op, Exercise)
                and op.kind == "select"
                and op.expect == "restore"
                and op.test_id == test_id
                and op.ordinal == check["ordinal"]
            ):
                action = dict(op.model_dump(), expect="command", effect=effect.model_dump())
                draft = Tour.model_validate(dict(plan.model_dump(), toggles=[action]))
                return draft, dict(
                    scope="DRAFT",
                    execution="NOT_RUN",
                    mode="command",
                    checks=1,
                    source_run=data["run_id"],
                    source_plan=data["plan_hash"],
                )
    raise ValueError("No corresponding selector reset with added controls")


def ui_map(
    folder: Annotated[Path, typer.Argument()],
    sha: Annotated[str, typer.Option()],
    previous: Annotated[Path | None, typer.Option()] = None,
    previous_sha: Annotated[str, typer.Option()] = "",
    draft: Annotated[Path | None, typer.Option()] = None,
    include_page: Annotated[
        list[str] | None,
        typer.Option(help="Only propose observed links matching these exact paths (repeatable)"),
    ] = None,
    mode: Annotated[
        str,
        typer.Option(
            help="Draft assets, pages, checks, changed or command. Compare viewport with --previous"
        ),
    ] = "checks",
    effect: Annotated[
        Path | None, typer.Option(help="Reviewed public field rule for a selector reset")
    ] = None,
) -> None:
    """Offline state map, structural diff and optional draft. Never visits the site."""
    try:
        if (mode == "command") != bool(effect) or (effect and (not draft or previous)):
            raise ValueError("Use --mode command with --effect and --draft")
        if include_page and (not draft or mode != "pages"):
            raise ValueError("Use --include-page with --mode pages and --draft")
        plan, data = load_map(folder, sha)
        result = summary(data, accessibility=plan.axe)
        if bool(previous) != bool(previous_sha):
            raise ValueError("Provide both previous options")
        if mode == "viewport":
            if not previous or draft:
                raise ValueError("Compare two discovery views without a draft")
            old, prior = load_map(previous, previous_sha)
            if (
                not plan.discover
                or plan.session
                or plan.toggles
                or plan.model_dump(exclude={"views"}) != old.model_dump(exclude={"views"})
                or plan.views == old.views
                or any(
                    d["gaps"] or len(d["runs"]) != 1 or d["runs"][0]["unreached"]
                    for d in (data, prior)
                )
            ):
                raise ValueError("Use complete matching plans that differ only by viewport")
            result["visibility"] = view_changes(prior["runs"][0], data["runs"][0])
        elif previous:
            result["delta"] = changes(plan, data, *load_map(previous, previous_sha))
        if draft:
            if effect:
                from .local_api import decode

                if not effect.is_file() or effect.is_symlink() or effect.stat().st_size > 2048:
                    raise ValueError("Use a small public effect definition")
                next_plan, info = command_draft(plan, data, decode(effect.read_bytes()))
            else:
                next_plan, info = propose(
                    plan, data, mode, result.get("delta"), include_pages=include_page or None
                )
            if draft.suffix.lower() != ".json" or draft.parent.resolve() == folder.resolve():
                raise ValueError("Use a fresh JSON file outside the evidence")
            with draft.open("x", encoding="utf8") as out:
                out.write(next_plan.model_dump_json(indent=2))
            result["draft"] = info
        typer.echo(json.dumps(result))
    except (KeyError, TypeError, ValueError, OSError, OverflowError, RecursionError) as exc:
        raise typer.BadParameter(
            "Check the pinned archive, discovery gaps, draft candidates and output path"
        ) from exc
