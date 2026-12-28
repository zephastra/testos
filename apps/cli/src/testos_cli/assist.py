"""One project entry point for interactive assistants and non-interactive callers."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import typer

from . import agent_kit, agent_review, connection
from .agent_proposal import PROPOSAL
from .guided import Reads

Row = dict[str, Any]


def read_request() -> Row:
    """Read a single bounded proposal, never a grant or an executable plan."""
    from .inline_journey import unique

    raw = sys.stdin.buffer.read(16385)
    if len(raw) > 16384:
        raise ValueError("Proposal too large")
    request = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(request, dict) or not request.get("objective"):
        raise ValueError("Expected a proposal")
    if isinstance(request.get("recipe"), dict):
        request["recipe"] = json.dumps(request["recipe"], separators=(",", ":"), allow_nan=False)
    return request


def propose(
    link: connection.Connection,
    objective: str = "",
    *,
    request: Row | None = None,
    describe: bool = False,
    brief: bool = False,
    after_fix: str = "",
    pick: str = "",
) -> Row:
    handlers: dict[str, Callable[..., Row]] = {
        "inspect_project": link.inspect_project,
        "propose_test_plan": link.propose_test_plan,
        "propose_retest": link.propose_retest,
        "test_result": link.result,
        "inspect_test": link.inspect,
    }
    reads = Reads(
        link.root,
        handlers,
        schemas={"inspect_project": agent_kit.DISCOVERY, "propose_test_plan": PROPOSAL},
    )
    if brief:
        return reads.read("inspect_project", {"brief": True})
    info = reads.read("inspect_project", {})
    guide = info["guide"]
    focus = info["focus"]
    choices = [c["arguments"] for c in guide["choices"]]
    response: Row = dict(
        focus=focus,
        choices=choices,
        questions=guide["questions"],
        quality=info["history"]["quality"],
        execution="NOT_RUN",
        release="UNDECIDED",
    )
    state = focus["state"]
    if pick:
        matches = [item for item in guide["actions"] if item["pick"] == pick]
        if len(matches) != 1 or objective or request or describe or after_fix:
            raise ValueError("Rediscover the project options")
        request = matches[0]["arguments"]
    if after_fix:
        if state != "COMPLETED" or objective != "retest":
            raise ValueError("Expected a completed failure")
        # propose_retest verifies the receipt and gate within the existing two-read budget.
    if describe:
        return dict(response, guide=guide, proposal_schema=PROPOSAL, next=focus["action"])
    if request and state not in ("COMPLETED", "NEEDS_APPROVAL", "EXPIRED"):
        raise ValueError("Resolve existing approval first")
    if state == "AVAILABLE":
        response["approval"] = reads.read("inspect_test", {})
        response["next"] = "run_test"
        return response
    if state == "COMPLETED" and not objective and not request:
        response["result"] = reads.read("test_result", {})
        response["next"] = "review_result"
        return response
    if state not in ("COMPLETED", "NEEDS_APPROVAL", "EXPIRED"):
        return dict(response, next="operator_review")
    tool = "propose_test_plan"
    args: Row = {}
    if request:
        args = request
    elif objective == "retest":
        if state != "COMPLETED":
            raise ValueError("Missing prior run")
        tool = "propose_retest"
    elif objective:
        matching = [c for c in choices if c["objective"] == objective]
        if len(matching) != 1:
            return dict(response, next="choose_scope")
        args = matching[0]
    elif focus["proposal"]:
        args = focus["proposal"]
    elif (
        state == "NEEDS_APPROVAL"
        and focus["action"] == "choose_scope"
        and focus["verified"] == 0
        and focus["unverified"] == 0
        and len(choices) == 2
        and {"objective": "project"} in choices
        and {"objective": "changes"} in choices
    ):
        # Without a baseline, offer the detected suite for local review.
        args = {"objective": "project"}
        response["basis"] = "initial_suite_without_baseline"
    elif focus["action"] == "choose_scope" and len(choices) == 1:
        args = choices[0]
    else:
        return dict(response, next=focus["action"])
    if (
        (not request or pick)
        and args.get("objective") == "journey"
        and "asset" in args
        and "recipe" not in args
    ):
        return dict(response, next="supply_recipe", journey=guide["journey"])
    result = reads.read(tool, args)
    response["draft"] = result
    if after_fix and (result.get("original") != after_fix or result.get("prior_gate") != "BLOCK"):
        raise ValueError("Failure changed before proposal")
    if result.get("state") == "RECOVERY_REQUIRED":
        return dict(response, next="restore_before_retest")
    if result.get("status") == "DRAFT" or (
        result.get("state") == "NEEDS_APPROVAL" and result.get("original")
    ):
        agent_review.remember(link, tool, args, result, reads.last_audit)
        response["next"] = "review-next"
    else:
        if request:
            agent_review.remember(link, tool, args, result, reads.last_audit)
        response["next"] = "resolve_missing_inputs"
    return response


def discover(start: Path) -> Path:
    """Use the nearest existing user binding within one checkout. Never create one."""
    for folder in (start, *start.parents):
        root = connection.project_link(folder)
        if root.exists() or root.is_symlink():
            connection.selected(None, folder)
            return folder
        if (folder / ".git").exists() or (folder / ".git").is_symlink():
            break
    raise ValueError("No linked project within this checkout")


def assist(
    project: Path = Path("."),
    objective: str = "",
    stdio: bool = False,
    plan_pin: str = "",
    describe: bool = False,
    brief: bool = typer.Option(
        False, "--brief", help="Show a short project summary without proposing or running tests."
    ),
    request: bool = False,
    resume: bool = typer.Option(
        False, "--resume", help="Find a linked parent within this checkout."
    ),
    after_fix: str = typer.Option("", help="Draft a retest for this specific BLOCK receipt."),
    revision: str | None = None,
    pick: str = "",
) -> None:
    """Use --describe to discover options and --request to draft from JSON on stdin."""
    try:
        project = project.resolve(strict=True)
        if resume:
            project = discover(project)
        root = connection.project_link(project)
        if (
            sum(map(bool, (stdio, objective, plan_pin, describe, brief, request, after_fix, pick)))
            > 1
        ):
            raise ValueError("Use only one mode")
        if revision is not None and not plan_pin:
            raise ValueError("A Git revision requires a pinned plan")
        if not root.exists() and not (plan_pin or resume or after_fix or pick):
            connection.start(root, project)
        link = connection.selected(None, project)
        if stdio:
            connection.link_serve(root, link.pin)
        elif plan_pin:
            from .ci_check import ci_check

            ci_check(project, None, plan_pin, False, revision=revision)
        else:
            typer.echo(
                json.dumps(
                    propose(
                        link,
                        "retest" if after_fix else objective,
                        after_fix=after_fix,
                        pick=pick,
                        request=read_request() if request else None,
                        describe=describe,
                        brief=brief,
                    )
                )
            )
    except typer.Exit:
        raise
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check project, connection, prior result and selected scope."
        ) from exc
