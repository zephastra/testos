"""One operator-approved, single-use slot per turn in a frozen local exploration."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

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

from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]
CLIENT = "local-ui-client"
TOOL = "try_control"
TTL = timedelta(minutes=10)


def request(pin: str, index: int) -> AgentActionRequest:
    return AgentActionRequest(
        request_id=f"{pin}-{index}",
        agent_principal_id=CLIENT,
        capability=AgentCapability.RUN_SUBMIT,
        resource=ResourceRef(kind=ResourceKind.SCENARIO, id=pin, tenant_id="local"),
        parameters=dict(plan=pin, turn=index, tool=TOOL, attempts=1),
    )


def grant(pin: str, index: int, start: datetime) -> HumanApproval:
    return HumanApproval(
        approval_id=f"{pin}-{index}",
        request_hash=agent_request_hash(request(pin, index)),
        tenant_id="local",
        requester_principal_id=CLIENT,
        requested_at=start,
        approved_at=start,
        expires_at=start + TTL,
        status=ApprovalStatus.APPROVED,
        approved_by="local-cli-operator",
        approver_kind=PrincipalKind.HUMAN,
        reason="One selection from the reviewed reversible browser plan at this turn.",
    )


class Slots:
    """Created once by the trusted CLI, before exposing any tools to the caller."""

    def __init__(self, root: Path, approval: str, limit: int) -> None:
        self.pin = fingerprint(approval)
        self.root = root
        now = datetime.now(UTC)
        self.grants = [grant(self.pin, i + 1, now) for i in range(limit)]
        self.executor = ToolExecutor(AgentBudget(ExecutionBudget(max_tool_calls=limit)))
        self.profile = AgentProfile(
            id=CLIENT,
            principal_id=CLIENT,
            tenant_id="local",
            capabilities={AgentCapability.RUN_SUBMIT: CapabilityLevel.ASK_FIRST},
        )
        resource = request(self.pin, 1).resource
        assert resource is not None
        self.context = AccessContext(
            tenant_id="local",
            principal_id=CLIENT,
            principal_kind=PrincipalKind.AGENT,
            authentication_mode="local",
            object_grants=frozenset(
                {
                    ObjectGrant(
                        resource=resource,
                        principal_id=CLIENT,
                        permissions=frozenset({Permission.RUN_SUBMIT}),
                    )
                }
            ),
        )
        write(root / "slots.json", dict(start=now.isoformat(), count=limit, pin=self.pin))

    def run(self, index: int, decision: Row, perform: Callable[[], Row]) -> Row:
        prefix = f"{index:03}"
        call = ToolInvocation(
            invocation_id=uuid4().hex,
            tool_name=TOOL,
            request=request(self.pin, index),
            arguments={"decision": fingerprint(decision)},
        )
        item: Row = {}

        def consume(auth: HumanApproval) -> HumanApproval:
            used = consume_agent_approval(auth)
            write(
                self.root / f"{prefix}-claim.json",
                dict(
                    invocation=call.invocation_id,
                    approval=used.model_dump(mode="json"),
                    decision=decision,
                ),
            )
            return used

        def handle(invocation: ToolInvocation, context: AccessContext) -> Row:
            if invocation != call or context != self.context:
                raise ValueError("Invocation changed")
            item.update(perform())
            return dict(decision=decision, item=item)

        self.executor.register(
            ToolDefinition(
                name=TOOL,
                enabled=True,
                max_calls_per_session=len(self.grants),
                capability=AgentCapability.RUN_SUBMIT,
                required_permission=Permission.RUN_SUBMIT,
                side_effects="external",
                parameter_schema=dict(
                    type="object",
                    required=["decision"],
                    properties={"decision": {"type": "string", "enum": [fingerprint(decision)]}},
                    additionalProperties=False,
                ),
            ),
            handle,
        )
        record = self.executor.execute(
            call, self.profile, self.context, self.grants[index - 1], approval_consumer=consume
        )
        write(
            self.root / f"{prefix}-execution.json",
            dict(
                record=record.model_dump(mode="json"),
                audit=self.executor.audit_event(record).model_dump(mode="json"),
            ),
        )
        if record.status != "SUCCEEDED" or not item:
            raise ValueError("No verified observation")
        return item


def check_slot(root: Path, index: int, pin: str, start: datetime, decision: Row, item: Row) -> None:
    receipt = read(root / f"{index:03}-execution.json")
    claim = read(root / f"{index:03}-claim.json")
    record = ToolExecutionRecord.model_validate(receipt["record"])
    audit = AuditEvent.model_validate(receipt["audit"])
    expected = ToolExecutor().audit_event(record)
    used = HumanApproval.model_validate(claim["approval"])
    approved = grant(pin, index, start)
    if (
        used.consumed_at is None
        or record.started_at is None
        or not start <= record.started_at <= used.consumed_at < approved.expires_at
        or used != consume_agent_approval(approved, used.consumed_at)
        or record.approval_id != approved.approval_id
        or record.request_hash != approved.request_hash
        or record.resource != request(pin, index).resource
        or record.agent_principal_id != CLIENT
        or record.tenant_id != "local"
        or record.invocation_id != claim["invocation"]
        or record.tool_name != TOOL
        or record.status != "SUCCEEDED"
        or record.outcome != AgentActionOutcome.ALLOW
        or record.result_digest != tool_result_digest(dict(decision=decision, item=item))
        or audit != expected.model_copy(update={"occurred_at": audit.occurred_at})
    ):
        raise ValueError("Unverified browser authorization or execution")
