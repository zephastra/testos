"""Local handoffs for separate clients. No model selection, approvals or implicit replay."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import typer

from . import agent_handoff, agent_memory, agent_profiles, agent_review
from .connection import Connection, selected
from .local_retest import read, write
from .project_scan import fingerprint
from .state_check import ERRORS

Row = dict[str, Any]


@contextmanager
def exclusive(root: Path, name: str = "relay.lock") -> Iterator[None]:
    # OS file locks are released when a process dies. Execution has its own durable claim.
    path = root / name
    if path.resolve() != path:
        raise ValueError("Invalid lock")
    with path.open("a+b") as fd:
        if sys.platform == "win32":
            import msvcrt

            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def profile(link: Connection, role: str, context: Row) -> Path:
    scope = agent_handoff.binding(link, role)
    args = ["agent-link-serve", str(link.root), link.pin, "--role", role, "--scope", scope]
    stamp = fingerprint([scope, context, agent_profiles.server_spec(args)])
    target = link.root / ("relay-" + stamp)
    stage = Path(tempfile.mkdtemp(dir=link.root, prefix="pending-"))
    try:
        agent_profiles.profiles(stage, args)
        write(stage / "context.json", context)
        agent_handoff.validate(link, role, scope)
        if not os.path.lexists(target):
            stage.rename(target)
        elif (
            target.resolve(strict=True) != target
            or not target.is_dir()
            or {p.name for p in target.iterdir()} != {p.name for p in stage.iterdir()}
            or any(
                p.resolve(strict=True) != p
                or not p.is_file()
                or p.stat().st_size != (stage / p.name).stat().st_size
                or p.read_bytes() != (stage / p.name).read_bytes()
                for p in target.iterdir()
            )
        ):
            raise ValueError("Changed client profile")
        return target
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def advance(
    link: Connection,
    execute: bool = False,
    max_retries: int = 2,
    expected: str = "",
    deadline: float | None = None,
) -> Row:
    if not 0 <= max_retries <= 8:
        raise ValueError("Invalid retry limit")
    link.bound_project()
    with exclusive(link.root):
        current = link.active()
        before = [link.pin, current.grant if current else None]
        info = agent_handoff.brief(link)
        token = fingerprint([before, info["state"], info.get("receipt"), info["next_role"]])
        if expected and expected != token:
            raise ValueError("Stale cross-client context")
        info["handoff"] = token
        depth = 0
        cursor = current
        while cursor and cursor.ticket["previous_sha"]:
            parent_digest = cursor.ticket["previous_sha"]
            path = Path(cursor.ticket["previous"])
            cursor, result, _ = agent_memory.load_entry(link, path.parent)
            if cursor.folder != path or result["receipt"] != parent_digest:
                raise ValueError("Invalid prior receipt")
            depth += 1
            if depth > max_retries:
                if info["state"] == "AVAILABLE":
                    return dict(info, next_role="operator", next_tool=None, stop="retry_limit")
                # A receipt may be older than the current operator's retry policy.
                # Count only the verified links. Do not present the lower bound as exact.
                info["truncated_history"] = True
                break
        if agent_review.context(link) != before:
            raise ValueError("Grant changed")
        if current and execute and info["state"] == "AVAILABLE":
            if current.inspect()["state"] != "AVAILABLE" or agent_review.context(link) != before:
                raise ValueError("Stale grant")
            if deadline is not None and time.monotonic() >= deadline:
                return dict(info, next_role="operator", next_tool=None, stop="wait_timeout")
            performed = current.run(require_fresh=True)
            info = agent_handoff.brief(link)
            if performed["receipt"] != info.get("receipt") or agent_review.context(link) != before:
                raise ValueError("Grant changed during execution")
            info["execution"] = "EXECUTED"
            info["handoff"] = fingerprint(
                [before, info["state"], info.get("receipt"), info["next_role"]]
            )
        info["retries_at_least" if info.get("truncated_history") else "retries"] = depth
        info["max_retries"] = max_retries
        if info.get("recovery_required") or info["next_role"] == "operator":
            reason = {
                "CLAIMED_UNKNOWN": "verify_effects_no_replay",
                "EXPIRED": "renew_approval",
            }.get(
                info["state"],
                "confirm_recovery" if info.get("recovery_required") else "manual_review",
            )
            return dict(
                info, next_role="operator", next_tool=None, stop="manual_review", recovery=reason
            )
        if info.get("gate") == "BLOCK":
            info["diagnostic"] = link.propose_retest()["diagnostic"]
            if depth >= max_retries:
                return dict(info, next_role="operator", next_tool=None, stop="retry_limit")
        suggestion = link.root / "suggestion.json"
        if (
            info["next_role"] in ("planner", "repair")
            and suggestion.exists()
            and read(suggestion)["binding"] == before
        ):
            try:
                item, reply, _ = agent_review.current_request(link)
            except ERRORS:
                return dict(info, next_role="operator", next_tool=None, stop="stale_suggestion")
            if item["tool"] == "propose_test_plan" and reply.get("missing"):
                info["missing"] = reply["missing"]
            if reply.get("status") == "DRAFT" or item["tool"] == "propose_retest":
                return dict(info, next_role="operator", next_tool=None, stop="review_next")
        if agent_review.context(link) != before:
            raise ValueError("Changed grant")
        context = {k: v for k, v in info.items() if k not in ("execution", "allowed_tools")}
        dest = profile(link, info["next_role"], context)
        if agent_review.context(link) != before:
            raise ValueError("Changed grant")
        return dict(info, profiles=str(dest))


def relay(
    connection: Path | None = None,
    project: Path | None = None,
    run_approved: bool = False,
    max_retries: int = 2,
    wait_seconds: int = 0,
    client: str = "",
    expect: str = "",
) -> None:
    """Prepare the next scoped profiles. Optionally run one already approved check."""
    try:
        from .connection import CLIENTS

        if client and client.lower() not in CLIENTS:
            raise ValueError("Unknown client")
        if not 0 <= wait_seconds <= 300:
            raise ValueError("Invalid wait")
        link = selected(connection, project)
        until = time.monotonic() + wait_seconds
        last = None
        while True:
            result = advance(
                link, run_approved, max_retries, expect, until if wait_seconds else None
            )
            if client and "profiles" in result:
                result["client"] = client.lower()
                result["profile"] = str(Path(result["profiles"]) / CLIENTS[client.lower()])
            if (
                wait_seconds
                and time.monotonic() >= until
                and result["execution"] == "NOT_RUN"
                and result["next_role"] in {"planner", "operator", "repair"}
                and result.get("stop") in {None, "review_next", "wait_timeout"}
            ):
                typer.echo(json.dumps(dict(result, timed_out=True)))
                raise typer.Exit(3)
            if result != last:
                typer.echo(json.dumps(result))
                last = result
            if (
                time.monotonic() >= until
                or result["execution"] == "EXECUTED"
                or result["next_role"] in {"reviewer", "runner"}
                or result.get("stop") not in {None, "review_next"}
            ):
                return
            time.sleep(min(1.0, max(0.0, until - time.monotonic())))
    except typer.Exit:
        raise
    except (*ERRORS, RuntimeError, ImportError) as exc:
        raise typer.BadParameter("Check relay lock, budget, active approval and evidence") from exc
