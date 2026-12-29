"""Project-scoped choices for the calling assistant. No independent grants or raw inputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from . import agent_kit, example_plan
from .project_scan import fingerprint

if TYPE_CHECKING:
    from .connection import Connection
    from .local_plan import Discovery

Row = dict[str, Any]


def guide(link: Connection, inventory: Row, memory: Row, capture: Discovery) -> Row:
    candidates = []
    questions = []
    targets = (
        example_plan.options(link.bound_project(), capture.files) if not inventory["tests"] else []
    )
    options = list(inventory["recommended_checks"])
    if targets:
        entry = dict(
            objective="examples",
            basis=["expression_inventory"],
            needs=["independent_examples", "operator_approval"],
            execution="NOT_RUN",
        )
        inventory["recommended_checks"].append(entry)
        options.insert(0, entry)
    saved = memory["templates"]
    for item in reversed(saved[-6:]):
        candidates.append(
            dict(
                arguments=dict(objective="reuse", asset=item["id"]),
                methods=item["methods"],
                basis=["verified_prior_scope"],
                needs=["review_current_scope", "operator_approval"],
            )
        )
    for option in options:
        obj = option["objective"]
        args: Row = dict(objective=obj)
        if obj == "regression":
            items = memory["regressions"]
            asset = next((r for r in reversed(items) if r.get("reopened")), items[-1])
            args["asset"] = asset["id"]
            candidates.append(
                dict(
                    arguments=args,
                    methods=asset["methods"],
                    basis=option["basis"],
                    needs=option["needs"],
                )
            )
            continue
        if obj == "examples" and len(targets) == 1:
            args["target"] = targets[0]["target"]
        candidates.append(dict(arguments=args, basis=option["basis"], needs=option["needs"]))
    from .inline_journey import catalog
    from .journey import guide as journey_guide
    from .rule_check import guide as contract_guide

    journey = journey_guide(link.bound_project())
    journey["inline"] = catalog(link.bound_project(), capture.specs)
    contract = contract_guide(link.bound_project())
    inline = journey["inline"]
    if inline["operations"] and not journey["draft_present"]:
        if inline.get("missing"):
            questions.append("Supply a public independent requirement in spec.md for write flows.")
        elif any(op["method"] != "GET" for op in inline["operations"]):
            candidates.append(
                dict(
                    arguments=dict(objective="journey", asset=inline["asset"]),
                    basis=["observed_operations"],
                    needs=["inline_recipe", "isolated_copy", "operator_approval"],
                )
            )
    if not candidates and not contract["draft_present"] and not journey["draft_present"]:
        questions.append(
            "Which public contract, trusted tests or observable outcome can be supplied?"
        )
    if targets and not contract["draft_present"] and not journey["draft_present"]:
        questions.append("Which target and independently specified results should be checked?")
    if inventory["signals"]["partial"]:
        questions.append("Some files were omitted. Confirm scope before claiming coverage.")
    if contract["draft_present"]:
        candidates.insert(
            0,
            dict(
                arguments=contract["proposal"],
                basis=["untrusted_local_draft"],
                needs=["independent_requirement_review", "operator_approval"],
            ),
        )
    if journey["draft_present"]:
        candidates.insert(
            0,
            dict(
                arguments=journey["proposal"],
                basis=["untrusted_local_draft"],
                needs=["approved_copy", "independent_requirement_review", "operator_approval"],
            ),
        )
    from .check_pack import catalog as pack_catalog
    from .delivery_draft import catalog as delivery_catalog

    pack = pack_catalog(link.bound_project(), memory, capture)
    if pack.get("missing"):
        questions.append("Validate testos-checks.json and review the available methods.")
    if pack.get("checks"):
        options_pack = pack["checks"]
        priority = sorted(
            item["index"]
            for item in regression_queue(options_pack, memory["unverified"])
            if item["recommend"]
        )
        priority = (
            priority
            or [c["index"] for c in options_pack if c["observed"]]
            or [c["index"] for c in options_pack]
        )
        needs = ["operator_approval"]
        if any(
            c.get("refresh_evidence") or not c["observed"]
            for c in options_pack
            if c["index"] in priority
        ):
            needs.insert(0, "refresh_observations")
        candidates.insert(
            0,
            dict(
                arguments=dict(
                    objective="pack",
                    asset=pack["asset"],
                    operations=priority,
                ),
                basis=["observed_check_catalog"],
                needs=needs,
            ),
        )
    return dict(
        pack=pack,
        delivery_sources=delivery_catalog(link.bound_project(), link.root, link.pin),
        format="agent-guide/1",
        journey=journey,
        contract=contract,
        choices=candidates,
        targets=targets,
        questions=questions,
        previous_unverified=memory["unverified"],
        execution="NOT_RUN",
        next_step="Choose a relevant proposal, resolve missing evidence, then review locally.",
    )


def coverage(pack: Row) -> Row:
    """One bucket per declared check. History never grants a fresh pass."""
    buckets: dict[str, list[int]] = {
        key: [] for key in ("missing", "never_run", "stale", "unresolved", "prior_pass")
    }
    checks = pack.get("checks", [])
    for check in checks:
        if not check["observed"]:
            key = "missing"
        elif not check.get("prior"):
            key = "never_run"
        elif check.get("changed") or check.get("source_changed"):
            key = "stale"
        elif check["prior"] != "PASS":
            key = "unresolved"
        else:
            key = "prior_pass"
        buckets[key].append(check["index"])
    return dict(
        scope="declared_checks",
        declared=len(checks) if "checks" in pack else None,
        required=[c["index"] for c in checks if c["required"]],
        buckets=buckets,
        execution="NOT_RUN",
    )


def regression_queue(checks: list[Row], unverified: int) -> list[Row]:
    """Rank verified evidence for review, preserving approved execution order."""
    result = []
    uncertain = any(c.get("dependency_unknown") for c in checks)
    for c in checks:
        reasons = list(c["reasons"])
        if uncertain:
            reasons.append("incomplete_dependency_graph")
        if unverified:
            reasons.append("incomplete_history")
        if not c["observed"]:
            reasons.append("missing_evidence")
        if not reasons:
            continue
        rank = (
            0
            if c.get("prior") == "BLOCK"
            or c["memory"]["recurrences"]
            or "prior_rule_failure" in reasons
            else 1
            if c.get("source_changed") or c.get("changed")
            else 2
        )
        result.append(
            dict(
                index=c["index"],
                rank=rank,
                # Missing optional evidence stays visible without blocking unrelated checks.
                recommend=bool(
                    c.get("required")
                    or c["observed"]
                    or c.get("source_changed")
                    or c.get("dependency_unknown")
                    or c.get("prior") in ("BLOCK", "INCONCLUSIVE")
                    or c["memory"]["recurrences"]
                    or "prior_rule_failure" in reasons
                ),
                reasons=reasons,
                last_failure=c["memory"]["last_failure"],
                last_repair=c["memory"].get("last_repair"),
                related_failures=c["memory"].get("related_failures", []),
                refresh=not c["observed"] or bool(c.get("refresh_evidence")),
            )
        )
    return sorted(result, key=lambda x: (x["rank"], x["index"]))


def focus(info: Row, state: str) -> Row:
    """Select a safe next action without selecting the user's test goal."""
    guide = info["guide"]
    history = info["history"]
    pack = guide["pack"]
    checks = pack.get("checks", [])
    refresh = [item["index"] for item in checks if item.get("refresh_evidence")]
    goal = next(
        (c["arguments"] for c in guide["choices"] if c["arguments"].get("objective") == "pack"),
        None,
    )
    action = "choose_scope"
    if pack.get("missing"):
        action = "repair_manifest"
    elif goal and set(refresh).intersection(goal["operations"]):
        action = "refresh_observations"
    elif goal:
        action = "propose_selected_checks"
    if state == "AVAILABLE":
        action = "inspect_approval"
    elif state == "COMPLETED":
        if action not in ("refresh_observations", "repair_manifest"):
            action = "read_result"
    elif state not in ("NEEDS_APPROVAL", "EXPIRED"):
        action = "operator_review"
    return dict(
        action=action,
        state=state,
        coverage=coverage(pack),
        regression_review=regression_queue(checks, history["unverified"]),
        next_tool={
            "inspect_approval": "inspect_test",
            "read_result": "test_result",
            "propose_selected_checks": "propose_test_plan",
        }.get(action),
        recovery={
            "CLAIMED_UNKNOWN": "Do not retry. Check worker, side effects and restoration.",
            "FAILED": "Review the failed invocation and restoration before a new approval.",
            "EXPIRED": "Ask the operator to review a new approval.",
        }.get(state),
        unverified=history["unverified"],
        verified=history["verified"],
        refresh=refresh,
        prior_failures=[x["index"] for x in checks if x["memory"]["last_failure"]],
        impacted=[x["index"] for x in checks if x.get("changed") or x.get("source_changed")],
        proposal=goal if action == "propose_selected_checks" else None,
        execution="NOT_RUN",
    )


def compact(info: Row) -> Row:
    """Project one verified discovery into a first-turn view without re-ranking actions."""
    guide = info["guide"]
    history = info["history"]
    recent = history["recent"]
    actions = guide["actions"]
    return dict(
        format="agent-brief/1",
        focus={k: v for k, v in info["focus"].items() if k != "regression_review"},
        guide=dict(
            actions=actions[:8],
            total_actions=len(actions),
            questions=guide["questions"],
        ),
        history=dict(
            latest={k: recent[-1][k] for k in ("receipt", "parent", "gate")} if recent else None,
            recurring=[
                {
                    k: p[k]
                    for k in ("id", "latest", "occurrences", "reopened", "latest_verified_retest")
                }
                for p in history["failure_patterns"]
                if p["reopened"]
            ][:3],
        ),
        full_view="Omit brief or use assist --describe for all choices, checks and recipes.",
        execution="NOT_RUN",
        release="UNDECIDED",
    )


def reuse(link: Connection, asset: str | None) -> tuple[Row, agent_kit.Session]:
    from .agent_memory import load_entry, review

    memory, _ = review(link)
    chosen = next((item for item in memory["templates"] if item["id"] == asset), None)
    if not chosen:
        raise ValueError("Choose a verified project template")
    session, report, record = load_entry(link, link.root / chosen["session"])
    if report["receipt"] != chosen["receipt"] or fingerprint(record) != session.ticket["plan_pin"]:
        raise ValueError("Receipt changed")
    return dict(
        objective="reuse",
        asset=asset,
        scope=chosen,
        status="DRAFT",
        execution="NOT_RUN",
        release="UNDECIDED",
        next_step="Review the frozen plan again locally.",
    ), session


def project_profile(
    connection: Path | None = None, project: Path | None = None, details: bool = False
) -> None:
    """Rebuild a redacted testing profile and reusable plans from verified local history."""
    from .connection import selected

    try:
        link = selected(connection, project)
        data = link.inspect_project()
        if details:
            data["guide"]["local_targets"] = [
                dict(target=i, **t, inputs=example_plan.probes(t, expr))
                for i, (t, expr, _) in enumerate(example_plan.inventory(link.project), 1)
            ]
        typer.echo(
            json.dumps(
                dict(
                    guide=data["guide"],
                    history=data["history"],
                    signals=data["signals"],
                    capabilities=link.list_capabilities()["methods"],
                )
            )
        )
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter("Check this project connection and its records") from exc
