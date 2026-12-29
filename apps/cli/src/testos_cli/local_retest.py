"""A human-approved repeat of one exact local run. MCP never receives a plan argument."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer
from testos_contracts import (
    AccessContext,
    AgentActionOutcome,
    AgentActionRequest,
    AgentCapability,
    AgentProfile,
    ApprovalStatus,
    AuditEvent,
    CapabilityLevel,
    ExecutionBudget,
    HumanApproval,
    ObjectGrant,
    Permission,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    ToolDefinition,
    ToolExecutionRecord,
    ToolInvocation,
)
from testos_policy import AgentBudget, ToolExecutor, agent_request_hash, consume_agent_approval
from testos_policy.tools import tool_result_digest

from .local_api import decode
from .local_fixture import regular
from .local_verification import Verification, summary, verify
from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]
AGENT = "local-retest-client"
NAME = "retest_local_verification"
MINUTES = 10


def write(path: Path, value: Record) -> None:
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def read(path: Path) -> Record:
    regular(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Invalid local record")
    return decode(path.read_bytes())


def original(root: Path, rid: str, sha: str) -> tuple[Record, Verification, str]:
    result = summary(root, rid, sha)
    if result["gate"] != "BLOCK" or result["recovery"] not in {
        "RESTORED",
        "UNCHANGED",
        "UNMANAGED",
    }:
        raise ValueError("A verified original failure with no pending recovery is required")
    scope = read(home(root) / "verification" / rid / "plan.json")
    if fingerprint(scope) != result["plan"]:
        raise ValueError("Original scope changed")
    plan = Verification.model_validate(scope["plan"])
    return result, plan, scope.get("fixture", {}).get("id", "")


def request(rid: str, sha: str, pin: str, tool: str = NAME) -> AgentActionRequest:
    return AgentActionRequest(
        request_id=rid,
        agent_principal_id=AGENT,
        capability=AgentCapability.RUN_SUBMIT,
        resource=ResourceRef(kind=ResourceKind.SCENARIO, id=pin, tenant_id="local"),
        parameters=dict(run=rid, sha=sha, plan=pin, tool=tool, attempts=1, minutes=MINUTES),
    )


def issue(root: Path, rid: str, sha: str, approved: str) -> Record:
    result, plan, fixture = original(root, rid, sha)
    preview = verify(root, plan, "", fixture=fixture)
    if preview["digest"] != result["plan"]:
        raise ValueError("Scope changed since failure")
    req = request(rid, sha, result["plan"])
    digest = agent_request_hash(req)
    if not approved:
        return dict(
            status="PREVIEW",
            approval_digest=digest,
            attempts=1,
            minutes=MINUTES,
            original=rid,
            verification=preview,
            next="Check the complete scope. Use --approve with approval_digest.",
        )
    if approved != digest:
        raise ValueError("Retest approval scope mismatch")
    auth = operator_approval(
        digest, "Operator explicitly confirmed one fixed local retest by digest."
    )
    payload = auth.model_dump(mode="json")
    grant = fingerprint(payload)
    folder = home(root) / "retests" / grant
    folder.mkdir(mode=0o700, parents=True)
    if folder.resolve() != folder:
        raise ValueError("Unexpected grant directory")
    write(folder / "approval.json", payload)
    return dict(
        status="APPROVED",
        original=rid,
        grant=grant,
        expires=auth.expires_at.isoformat(),
        attempts=1,
    )


def operator_approval(digest: str, reason: str) -> HumanApproval:
    now = datetime.now(UTC)
    return HumanApproval(
        approval_id=uuid4().hex,
        request_hash=digest,
        tenant_id="local",
        requester_principal_id=AGENT,
        requested_at=now,
        approved_at=now,
        expires_at=now + timedelta(minutes=MINUTES),
        status=ApprovalStatus.APPROVED,
        approved_by="local-cli-operator",
        approver_kind=PrincipalKind.HUMAN,
        reason=reason,
    )


def approve_retest(
    run_id: str,
    sha: str = typer.Option(...),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option(""),
) -> None:
    """Review a blocked local run and issue a separate one-use CLI or MCP retest grant."""
    try:
        result = issue(project, run_id, sha, approve)
    except (
        KeyError,
        ValueError,
        TypeError,
        ImportError,
        OSError,
        RuntimeError,
        RecursionError,
    ) as exc:
        typer.echo("INCONCLUSIVE: check the failure, evidence, engine and approval", err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, indent=2))


def _approval(root: Path, grant: str) -> tuple[Path, HumanApproval]:
    if not re.fullmatch("[a-f0-9]{64}", grant):
        raise ValueError("Invalid grant")
    folder = home(root) / "retests" / grant
    raw = read(folder / "approval.json")
    if fingerprint(raw) != grant:
        raise ValueError("Grant changed")
    return folder, HumanApproval.model_validate(raw)


def _absent(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def status(root: Path, rid: str, sha: str, grant: str) -> Record:
    """Reconcile a possibly lost reply. Never re-run, issue or consume an approval here."""
    folder, auth = _approval(root, grant)
    before, _, _ = original(root, rid, sha)
    req = request(rid, sha, before["plan"])
    state = reconcile(folder, auth, req, NAME)
    if state["state"] != "COMPLETED":
        return state
    result = state["result"]
    if (
        result["original"] != rid
        or result["original_sha"] != sha
        or result["id"] == rid
        or result["plan"] != before["plan"]
        or result["release"] != "UNDECIDED"
        or result != dict(summary(root, result["id"], result["sha"]), sha=result["sha"])
    ):
        raise ValueError("Unverified retest")
    return dict(
        state="COMPLETED",
        id=result["id"],
        sha=result["sha"],
        gate=result["gate"],
        recovery=result["recovery"],
        release="UNDECIDED",
    )


def _stranded(folder: Path) -> bool:
    # A missing claim does not make an attempt reusable if downstream files survived.
    return not _absent(folder / "result") or any(
        re.fullmatch(r"[0-9a-f]{32}\.json", entry.name) for entry in folder.iterdir()
    )


def _interrupted(checkpoint: str) -> Record:
    return dict(
        state="CLAIMED_UNKNOWN",
        gate="INCONCLUSIVE",
        release="UNDECIDED",
        checkpoint=checkpoint,
        replay_allowed=False,
        next_step="Check status. Do not retry. Verify effects and restoration with the operator.",
    )


def reconcile(folder: Path, auth: HumanApproval, req: AgentActionRequest, name: str) -> Record:
    """Validate the exclusive claim, audit and result before exposing a saved response."""
    if (
        auth.status != ApprovalStatus.APPROVED
        or auth.request_hash != agent_request_hash(req)
        or auth.tenant_id != "local"
        or auth.requester_principal_id != AGENT
        or auth.approver_kind != PrincipalKind.HUMAN
        or auth.approved_at is None
        or auth.expires_at - auth.approved_at != timedelta(minutes=MINUTES)
    ):
        raise ValueError("Approval does not match this run")
    unknown = dict(gate="INCONCLUSIVE", release="UNDECIDED")
    claimed = folder / "claimed.json"
    if _absent(claimed):
        if _stranded(folder):
            return _interrupted("missing_claim")
        state = "AVAILABLE" if datetime.now(UTC) < auth.expires_at else "EXPIRED"
        return dict(state=state, **unknown)
    claim = read(claimed)
    iid = claim["invocation"]
    used = HumanApproval.model_validate(claim["approval"])
    when = used.consumed_at
    if (
        not re.fullmatch("[a-f0-9]{32}", iid)
        or when is None
        or when < auth.approved_at
        or used != consume_agent_approval(auth, when)
    ):
        raise ValueError("Invalid claim")
    path = folder / f"{iid}.json"
    if _absent(path):
        saved = not _absent(folder / "result" / "receipt.json")
        return _interrupted("unaudited_result" if saved else "awaiting_receipt")
    receipt = read(path)
    record = ToolExecutionRecord.model_validate(receipt["record"])
    audit = AuditEvent.model_validate(receipt["audit"])
    expected = ToolExecutor().audit_event(record)
    if (
        record.invocation_id != iid
        or record.request_hash != auth.request_hash
        or record.tool_name != name
        or record.agent_principal_id != AGENT
        or record.tenant_id != "local"
        or record.resource != req.resource
        or record.started_at is None
        or not auth.approved_at <= record.started_at <= when
        or record.finished_at is None
        or record.finished_at < record.started_at
        or audit != expected.model_copy(update={"occurred_at": audit.occurred_at})
        or not when <= audit.occurred_at <= datetime.fromisoformat(receipt["finished"])
    ):
        raise ValueError("Invalid receipt")
    if record.status == "FAILED" and not receipt["result"]:
        return dict(state="FAILED", **unknown)
    result = receipt["result"]
    if (
        record.status != "SUCCEEDED"
        or record.outcome != AgentActionOutcome.ALLOW
        or record.approval_id != auth.approval_id
        or record.result_digest != tool_result_digest(result)
    ):
        raise ValueError("Unverified retest")
    return dict(state="COMPLETED", result=result)


def retest_status(
    run_id: str,
    sha: str = typer.Option(...),
    grant: str = typer.Option(...),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
) -> None:
    """Read a one-use retest receipt after a disconnection. Never executes a test."""
    try:
        result = status(project, run_id, sha, grant)
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, RecursionError, OverflowError):
        result = dict(state="UNVERIFIED", gate="INCONCLUSIVE", release="UNDECIDED")
    typer.echo(json.dumps(result, indent=2))
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))


def repeat(root: Path, rid: str, sha: str, grant: str) -> Record:
    """Never trust paths, grants or targets from the tool caller."""
    folder, approval = _approval(root, grant)
    result, plan, fixture = original(root, rid, sha)
    req = request(rid, sha, result["plan"])

    def run_once() -> Record:
        parent = dict(id=rid, sha=sha)
        run = verify(root, plan, result["plan"], fixture=fixture, parent=parent)
        return dict(summary(root, run["id"], run["sha"]), sha=run["sha"], original=rid)

    return execute_once(folder, req, approval, NAME, run_once)


def execute_once(
    folder: Path,
    req: AgentActionRequest,
    approval: HumanApproval,
    name: str,
    action: Callable[[], Record],
) -> Record:
    """Share the approval, exclusive claim and audit path across fixed local tools."""
    resource = req.resource
    assert resource is not None
    profile = AgentProfile(
        id=AGENT,
        tenant_id="local",
        principal_id=AGENT,
        capabilities={AgentCapability.RUN_SUBMIT: CapabilityLevel.ASK_FIRST},
    )
    context = AccessContext(
        tenant_id="local",
        principal_id=AGENT,
        principal_kind=PrincipalKind.AGENT,
        authentication_mode="local",
        object_grants=frozenset(
            {
                ObjectGrant(
                    resource=resource,
                    principal_id=AGENT,
                    permissions=frozenset({Permission.RUN_SUBMIT}),
                )
            }
        ),
    )
    executor = ToolExecutor(AgentBudget(ExecutionBudget(max_tool_calls=1)))
    invocation = ToolInvocation(invocation_id=uuid4().hex, request=req, tool_name=name)
    outcome: Record = {}

    def consume(auth: HumanApproval) -> HumanApproval:
        if _absent(folder / "claimed.json") and _stranded(folder):
            raise ValueError("Missing claim for an earlier attempt")
        used = consume_agent_approval(auth)
        # O_EXCL survives client restarts. A crash consumes this attempt, never retries it.
        write(
            folder / "claimed.json",
            dict(invocation=invocation.invocation_id, approval=used.model_dump(mode="json")),
        )
        return used

    def handle(call: ToolInvocation, ctx: AccessContext) -> Record:
        if req != call.request or ctx != context:
            raise ValueError("Invocation changed")
        outcome.update(action())
        return outcome

    executor.register(
        ToolDefinition(
            name=name,
            enabled=True,
            capability=AgentCapability.RUN_SUBMIT,
            required_permission=Permission.RUN_SUBMIT,
            side_effects="external",
            parameter_schema=dict(type="object", properties={}, additionalProperties=False),
        ),
        handle,
    )
    record = executor.execute(invocation, profile, context, approval, approval_consumer=consume)
    receipt = dict(
        record=record.model_dump(mode="json"),
        audit=executor.audit_event(record).model_dump(mode="json"),
        finished=datetime.now(UTC).isoformat(),
        result=outcome,
    )
    write(folder / (invocation.invocation_id + ".json"), receipt)
    if record.status != "SUCCEEDED" or not outcome:
        return dict(gate="INCONCLUSIVE", release="UNDECIDED", reason="retest_unavailable")
    return outcome


def retest_local(
    run_id: str,
    sha: str = typer.Option(...),
    grant: str = typer.Option(...),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
) -> None:
    """Use a single previously authorized local retest grant."""
    try:
        result = repeat(project, run_id, sha, grant)
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, RecursionError) as exc:
        typer.echo("INCONCLUSIVE: no verified retest available", err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, indent=2))
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))
