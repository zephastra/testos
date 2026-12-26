"""Compile a bounded local goal or affected set to an existing, approved project suite."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import typer
from pydantic import BaseModel, ConfigDict, Field

from . import project_center, project_suite
from .project_impact import dependencies
from .project_scan import PRIVATE, fingerprint, scan

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]


class Focus(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["goal", "targeted", "full"]
    basis: str = Field(pattern="^[0-9a-f]{64}$")
    tests: list[str] = Field(min_length=1, max_length=64)


def terms(text: str) -> set[str]:
    """Only match local identifiers, never invent tests or expectations."""
    parts = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    tokens = set(re.findall(r"[a-z][a-z0-9]{2,}", parts.lower()))
    for word in re.findall(r"[\u4e00-\u9fff]+", text):
        tokens.update(word[i : i + 2] for i in range(len(word) - 1))
    return tokens - set(
        "test tests should must shall returns return when then with the and not"
        " 必须 应当 测试".split()
    )


def matches(goal: str, data: Row, graph: Row) -> list[str]:
    requested = terms(goal)
    chosen = []
    for name in data["tests"]:
        names = [name, *graph.get(name, [])]
        identifiers = " ".join(str(Path(p).with_suffix("")) for p in names)
        if requested & terms(identifiers):
            chosen.append(name)
    return sorted(set(chosen))


def hashes(files: dict[str, bytes]) -> dict[str, str]:
    return {p: hashlib.sha256(raw).hexdigest() for p, raw in files.items()}


def build(root: Path, focus: Focus, files: dict[str, bytes], data: Row | None = None) -> Row:
    """Rebuild the exact reviewed list; never reselect using newer history on retest."""
    if data is None:
        data = scan(root, inventory=files)
    names = set(focus.tests)
    if focus.mode == "full" and names != set(data["tests"]):
        raise ValueError("Full suite must include every test")
    if focus.tests != sorted(names) or names - set(data["tests"]):
        raise ValueError("Missing or duplicate test")
    edges, _ = dependencies(files)
    row = dict(
        root=str(root),
        tests=data["tests"],
        snapshot=data["snapshot"],
        incomplete=bool(data["skipped"] or data["truncated"]),
        limits=data["limits"],
        omitted=data["omitted"],
        impact=dict(
            dependencies=edges, selected=focus.tests, review_required=[], history_first=[], base=""
        ),
    )
    plan = project_suite.prepare(row, files)
    actual = {name for entry in plan["cases"] for name in entry.get("tests", [entry["test"]])}
    if actual != names or plan["gaps"]:
        raise ValueError("Unresolved project scope or missing driver")
    plan["focus"] = focus.model_dump()
    return plan


def since_pass(
    link: Connection, files: dict[str, bytes]
) -> tuple[tuple[str, list[str], bool] | None, int]:
    """Compare against the most recent verified complete run even after a new commit."""
    from .agent_kit import ERRORS
    from .agent_memory import load_entry

    latest = ""
    revision = None
    invalid = 0
    now = hashes(files)
    for folder in link.root.iterdir():
        if not re.fullmatch("[0-9a-f]{64}", folder.name):
            continue
        try:
            session, result, record = load_entry(link, folder)
            if result.get("gate") != "PASS" or record.get("format") != "agent-plan/5":
                continue
            suite = record["pins"]["project"]["suite"]
            if set(suite["focus"]["tests"]) != set(suite["test_hashes"]):
                continue
            old = record["subject"]["file_hashes"]
            if fingerprint(old) != record["subject"]["snapshot"]:
                raise ValueError("Incomplete approved baseline")
            when = str(session.auth.approved_at)
            if when > latest:
                latest = when
                changed = sorted(n for n in old.keys() | now.keys() if old.get(n) != now.get(n))
                revision = (result["receipt"], changed, bool(old.keys() - now.keys()))
        except ERRORS:
            invalid += 1
    return revision, invalid


def draft(
    link: Connection, objective: str, rule: int | None = None, goal: str = ""
) -> tuple[Row, Row]:
    root = link.bound_project()
    files: dict[str, bytes] = {}
    data = scan(root, inventory=files)
    response: Row = dict(
        status="NEEDS_INPUT",
        objective=objective,
        tests=len(data["tests"]),
        rules=len(data["rules"]),
        execution="NOT_RUN",
        release="UNDECIDED",
        missing=[],
    )

    def missing(key: str) -> tuple[Row, Row]:
        response["missing"] = [key]
        response["next_step"] = "Resolve local scope. No tests were run."
        return response, {}

    if not data["tests"]:
        return missing("recognized_project_tests")
    if data["skipped"] or data["truncated"]:
        return missing("complete_inventory")
    revision, invalid = since_pass(link, files) if objective == "changes" else (None, 0)
    impact, _, errors = project_center.selection(root, files, data, "HEAD", revision=revision)
    errors += invalid
    if objective == "changes":
        response.update(
            baseline="verified_full_pass" if revision else "git_or_full", invalid_history=errors
        )
    if (
        len(data["tests"]) > 64
        and (errors or len(impact["selected"]) > 64)
        and objective == "changes"
    ):
        return missing("narrow_project_scope")
    if impact["review_required"]:
        return missing("review_changed_historical_tests")
    if objective == "requirement":
        if rule is not None:
            if goal or type(rule) is not int or not 1 <= rule <= len(data["rules"]):
                raise ValueError("Choose one observed requirement")
            goal = data["rules"][rule - 1]["text"]
        if not goal.strip() or len(goal) > 280 or PRIVATE.search(goal):
            return missing("one_public_local_requirement")
        selected = matches(goal, data, impact["dependencies"])
        if not selected:
            return missing("no_matching_test_identifier")
        if len(selected) > 64:
            return missing("narrow_project_scope")
        focus = Focus(mode="goal", basis=fingerprint(goal), tests=selected)
        response.update(
            rule=rule, match="identifier_hint_only", acceptance="existing_assertions_only"
        )
    elif objective == "changes" and not goal and rule is None:
        selected = sorted(data["tests"]) if errors else impact["selected"]
        focus = Focus(
            mode="full" if errors else impact["mode"],
            basis=fingerprint([impact["base"], impact["changed"]]),
            tests=selected,
        )
        response.update(
            changed=len(impact["changed"]),
            historical=len(impact["history_first"]),
            observed=len(impact["observed_tests"]),
            fallback=bool(errors or impact["reasons"]),
        )
    else:
        raise ValueError("Invalid selection")
    try:
        suite = build(root, focus, files, data)
    except ValueError:
        return missing("review_unavailable_test_entries")
    recipe = dict(format="agent-plan/5", project=True, focus=focus.model_dump())
    response.update(
        status="DRAFT",
        plan=fingerprint(recipe),
        mode=focus.mode,
        scope=fingerprint(suite),
        selected=len(focus.tests),
        omitted=len(data["tests"]) - len(focus.tests),
        selected_tests=[
            i for i, name in enumerate(sorted(data["tests"]), 1) if name in focus.tests
        ],
        next_step="Review exact trusted tests in TestOS-Review. Only selected tests are checked.",
    )
    return response, recipe


def plan_project(
    connection: Path | None = None,
    goal: str = "",
    rule: int | None = None,
    changes: bool = False,
    save: bool = False,
) -> None:
    """Review an offline goal, numbered requirement or change set. --save writes a new draft."""
    from .connection import operator
    from .local_retest import write

    try:
        link = operator(connection)
        if not (goal or changes or rule is not None):
            data = scan(link.bound_project())
            typer.echo(
                json.dumps(
                    dict(
                        rules=[
                            dict(index=i, source=r["source"], line=r["line"])
                            for i, r in enumerate(data["rules"], 1)
                        ],
                        execution="NOT_RUN",
                    ),
                    ensure_ascii=False,
                )
            )
            return
        response, plan = draft(link, "changes" if changes else "requirement", rule, goal)
        if plan:
            name = "testos-" + fingerprint(plan) + ".json"
            path = link.project / name
            response.update(local_tests=plan["focus"]["tests"], saved=save)
            if save:
                if path.is_symlink() or path.exists():
                    raise ValueError("Use existing plan")
                write(path, plan)
                response.update(plan_file=name)
        typer.echo(json.dumps(response, ensure_ascii=False))
        if not plan:
            raise typer.Exit(2)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise typer.BadParameter("Review the local goal, existing plan and test scope.") from exc
