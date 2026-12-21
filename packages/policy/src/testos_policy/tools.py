import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock

from testos_contracts import (
    AccessContext,
    AccessDecision,
    AgentActionOutcome,
    AgentProfile,
    ApprovalStatus,
    AuditEvent,
    CapabilityLevel,
    HumanApproval,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    ToolDefinition,
    ToolExecutionRecord,
    ToolInvocation,
)

from .agent import agent_request_hash, evaluate_agent_action
from .authorization import authorize
from .budget import AgentBudget, BudgetExceeded


class ToolArgumentError(ValueError):
    """Raised when tool arguments do not satisfy the registered schema."""


def _validate_type(value: object, expected: str, path: str) -> None:
    matches = {
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "number": lambda item: isinstance(item, (int, float))
        and not isinstance(item, bool)
        and math.isfinite(item),
        "boolean": lambda item: isinstance(item, bool),
        "null": lambda item: item is None,
    }
    if expected not in matches:
        raise ToolArgumentError(f"unsupported schema type at {path}: {expected}")
    if not matches[expected](value):
        raise ToolArgumentError(f"argument {path} must be {expected}")


def validate_tool_arguments(arguments: dict[str, object], schema: dict[str, object]) -> None:
    """Validate the small, non-executable JSON Schema subset used by TestOS tools."""
    if schema.get("type", "object") != "object":
        raise ToolArgumentError("tool schema root must be an object")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise ToolArgumentError("tool schema properties must be an object")
    required = schema.get("required", [])
    if not isinstance(required, list) or any(not isinstance(x, str) for x in required):
        raise ToolArgumentError("tool schema required must be a string array")
    for name in required:
        if name not in arguments:
            raise ToolArgumentError(f"missing required argument: {name}")
    if schema.get("additionalProperties") is False:
        unknown = set(arguments) - set(properties)
        if unknown:
            raise ToolArgumentError(f"unknown arguments: {', '.join(sorted(unknown))}")
    for name, value in arguments.items():
        definition = properties.get(name, {})
        if not isinstance(definition, dict):
            raise ToolArgumentError(f"invalid schema for argument: {name}")
        _validate_schema_value(value, definition, name)


def _schema_int(schema: dict[str, object], key: str) -> int | None:
    value = schema.get(key)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ToolArgumentError(f"schema {key} must be an integer")
    return value


def _schema_number(schema: dict[str, object], key: str) -> float | None:
    value = schema.get(key)
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ToolArgumentError(f"schema {key} must be a number")
    return float(value)


def _validate_schema_value(value: object, schema: dict[str, object], path: str) -> None:
    expected = schema.get("type")
    if isinstance(expected, str):
        _validate_type(value, expected, path)
    enum_values = schema.get("enum")
    if enum_values is not None:
        if not isinstance(enum_values, list):
            raise ToolArgumentError("schema enum must be an array")
        if value not in enum_values:
            raise ToolArgumentError(f"argument {path} is outside its enum")
    if isinstance(value, str):
        min_length = _schema_int(schema, "minLength")
        max_length = _schema_int(schema, "maxLength")
        if min_length is not None and len(value) < min_length:
            raise ToolArgumentError(f"argument {path} is too short")
        if max_length is not None and len(value) > max_length:
            raise ToolArgumentError(f"argument {path} is too long")
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and re.search(pattern, value) is None:
            raise ToolArgumentError(f"argument {path} does not match its pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = _schema_number(schema, "minimum")
        maximum = _schema_number(schema, "maximum")
        if minimum is not None and value < minimum:
            raise ToolArgumentError(f"argument {path} is below minimum")
        if maximum is not None and value > maximum:
            raise ToolArgumentError(f"argument {path} is above maximum")
    if isinstance(value, list):
        min_items = _schema_int(schema, "minItems")
        max_items = _schema_int(schema, "maxItems")
        if min_items is not None and len(value) < min_items:
            raise ToolArgumentError(f"argument {path} has too few items")
        if max_items is not None and len(value) > max_items:
            raise ToolArgumentError(f"argument {path} has too many items")
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                _validate_schema_value(item, items, f"{path}[{index}]")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            raise ToolArgumentError("schema properties must be an object")
        for name, item in value.items():
            child = properties.get(name, {})
            if isinstance(child, dict):
                _validate_schema_value(item, child, f"{path}.{name}")


ToolHandler = Callable[[ToolInvocation, AccessContext], object]


def tool_result_digest(result: object) -> str:
    """Canonical representation shared by execution and offline receipt verification."""
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _invocation_digest(invocation: ToolInvocation) -> str:
    payload = {
        "request_hash": agent_request_hash(invocation.request),
        "tool_name": invocation.tool_name,
        "tool_version": invocation.tool_version,
        "arguments": invocation.arguments,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class _RegisteredTool:
    definition: ToolDefinition
    handler: ToolHandler | None


class ToolExecutor:
    """Default-deny tool runtime with idempotency, budget and audit records.

    No real tools are enabled by default. A deployment must explicitly register an
    implementation and opt in after its side effects and approval policy are reviewed.
    """

    def __init__(self, budget: AgentBudget | None = None) -> None:
        self.budget = budget or AgentBudget()
        self._tools: dict[str, _RegisteredTool] = {}
        self._records: dict[str, ToolExecutionRecord] = {}
        self._invocation_digests: dict[str, str] = {}
        self._consumed_approvals: set[str] = set()
        self._approvals_in_flight: set[str] = set()
        self._tool_calls: dict[str, int] = {}
        self._lock = RLock()

    def register(self, definition: ToolDefinition, handler: ToolHandler | None = None) -> None:
        if not definition.enabled and handler is not None:
            raise ValueError("a disabled tool cannot register an executable handler")
        with self._lock:
            self._tools[definition.name] = _RegisteredTool(definition, handler)

    def execute(
        self,
        invocation: ToolInvocation,
        profile: AgentProfile,
        context: AccessContext,
        approval: HumanApproval | None = None,
        *,
        now: datetime | None = None,
        approval_consumer: Callable[[HumanApproval], HumanApproval] | None = None,
        cost: float = 0.0,
        output_tokens: int = 0,
        wall_seconds: float = 0.0,
    ) -> ToolExecutionRecord:
        executed_at = now or datetime.now(UTC)
        if now is not None and now.tzinfo is None:
            raise ValueError("execution time must be timezone-aware")
        digest = _invocation_digest(invocation)
        with self._lock:
            existing = self._records.get(invocation.invocation_id)
            if existing is not None:
                if existing.status == "PENDING":
                    raise RuntimeError("tool invocation is already executing")
                if self._invocation_digests.get(invocation.invocation_id) != digest:
                    raise ToolArgumentError("invocation id was reused with a different request")
                return existing
            self._invocation_digests[invocation.invocation_id] = digest
            resource = invocation.request.resource or ResourceRef(
                kind=ResourceKind.TOOL_EXECUTION,
                id=invocation.invocation_id,
                tenant_id=context.tenant_id,
            )
            base = {
                "invocation_id": invocation.invocation_id,
                "tenant_id": context.tenant_id,
                "agent_principal_id": context.principal_id,
                "tool_name": invocation.tool_name,
                "request_hash": agent_request_hash(invocation.request),
                "resource": resource,
            }
            pending = ToolExecutionRecord.model_validate(
                {
                    **base,
                    "outcome": AgentActionOutcome.DENY,
                    "status": "PENDING",
                    "started_at": executed_at,
                }
            )
            self._records[invocation.invocation_id] = pending

        reservation_id: str | None = None
        try:
            registered = self._tools.get(invocation.tool_name)
            if registered is None:
                return self._finish(pending, status="FAILED", reasons=("tool is not registered",))
            tool = registered.definition
            if not tool.enabled or registered.handler is None:
                return self._finish(pending, status="FAILED", reasons=("tool is disabled",))
            if tool.version != invocation.tool_version:
                return self._finish(pending, status="FAILED", reasons=("tool version mismatch",))
            if tool.capability != invocation.request.capability:
                return self._finish(
                    pending, status="FAILED", reasons=("tool capability does not match request",)
                )
            if self._tool_calls.get(tool.name, 0) >= tool.max_calls_per_session:
                return self._finish(
                    pending, status="FAILED", reasons=("tool session call limit reached",)
                )
            if tool.required_permission is not None:
                access = authorize(
                    context, tool.required_permission, invocation.request.resource
                )
                if access.decision == AccessDecision.DENY:
                    return self._finish(pending, status="FAILED", reasons=(access.reason,))
            validate_tool_arguments(invocation.arguments, tool.parameter_schema)
            effective_profile = profile
            if tool.side_effects == "external":
                effective_profile = profile.model_copy(
                    update={
                        "capabilities": {
                            **profile.capabilities,
                            invocation.request.capability: CapabilityLevel.ASK_FIRST,
                        }
                    }
                )
            decision = evaluate_agent_action(
                effective_profile, context, invocation.request, approval, executed_at
            )
            if decision.outcome != AgentActionOutcome.ALLOW:
                status = (
                    "CANCELLED"
                    if decision.outcome == AgentActionOutcome.REQUIRE_APPROVAL
                    else "FAILED"
                )
                return self._finish(
                    pending,
                    status=status,
                    reasons=decision.reasons,
                    approval_id=decision.approval_id,
                )
            if tool.side_effects == "external" and decision.approval_id is None:
                return self._finish(
                    pending,
                    status="CANCELLED",
                    reasons=("external side effects require human approval",),
                )
            if decision.approval_id is not None:
                if approval is None or approval_consumer is None:
                    return self._finish(
                        pending,
                        status="FAILED",
                        reasons=("approval requires a transactional consumer",),
                    )
                with self._lock:
                    if decision.approval_id in self._consumed_approvals:
                        return self._finish(
                            pending, status="FAILED", reasons=("approval was already consumed",)
                        )
                    if decision.approval_id in self._approvals_in_flight:
                        return self._finish(
                            pending, status="FAILED", reasons=("approval is being consumed",)
                        )
                    self._approvals_in_flight.add(decision.approval_id)
                try:
                    consumed = approval_consumer(approval)
                except Exception:
                    with self._lock:
                        self._approvals_in_flight.discard(decision.approval_id)
                    raise
                with self._lock:
                    self._approvals_in_flight.discard(decision.approval_id)
                    self._consumed_approvals.add(decision.approval_id)
                if consumed.status != ApprovalStatus.CONSUMED:
                    return self._finish(
                        pending,
                        status="FAILED",
                        reasons=("approval consumer did not consume the approval",),
                    )
            reservation = self.budget.reserve(
                output_tokens=output_tokens,
                cost=cost,
                tool_calls=1,
                wall_seconds=wall_seconds,
                now=executed_at,
            )
            reservation_id = reservation.reservation_id
            approved = pending.model_copy(
                update={
                    "outcome": AgentActionOutcome.ALLOW,
                    "approval_id": decision.approval_id,
                    "reservation_id": reservation_id,
                }
            )
            self._replace(approved)
            handler = registered.handler
            if handler is None:
                return self._finish(pending, status="FAILED", reasons=("tool is disabled",))
            with self._lock:
                self._tool_calls[tool.name] = self._tool_calls.get(tool.name, 0) + 1
            result = handler(invocation, context)
            digest = tool_result_digest(result)
            self.budget.settle(reservation_id)
            reservation_id = None
            return self._finish(
                approved, status="SUCCEEDED", result_digest=digest, finished_at=executed_at
            )
        except BudgetExceeded as exc:
            if reservation_id is not None:
                self.budget.release(reservation_id)
                reservation_id = None
            return self._finish(pending, status="FAILED", reasons=(str(exc),))
        except ToolArgumentError as exc:
            return self._finish(pending, status="FAILED", reasons=(str(exc),))
        except Exception as exc:
            return self._finish(
                pending,
                status="FAILED",
                reasons=(f"tool execution failed: {type(exc).__name__}",),
            )
        finally:
            if reservation_id is not None:
                self.budget.release(reservation_id)

    def _replace(self, record: ToolExecutionRecord) -> None:
        with self._lock:
            self._records[record.invocation_id] = record

    def _finish(
        self,
        record: ToolExecutionRecord,
        *,
        status: str,
        reasons: tuple[str, ...] = (),
        **updates: object,
    ) -> ToolExecutionRecord:
        finished = record.model_copy(
            update={
                "status": status,
                "reasons": reasons,
                "finished_at": updates.pop("finished_at", datetime.now(UTC)),
                **updates,
            }
        )
        self._replace(finished)
        return finished

    def audit_event(self, record: ToolExecutionRecord) -> AuditEvent:
        return AuditEvent(
            event_id=f"tool-{record.invocation_id}",
            tenant_id=record.tenant_id,
            actor_principal_id=record.agent_principal_id,
            actor_kind=PrincipalKind.AGENT,
            action="agent.tool.execute",
            resource=record.resource
            or ResourceRef(
                kind=ResourceKind.TOOL_EXECUTION,
                id=record.invocation_id,
                tenant_id=record.tenant_id,
            ),
            decision=(
                AccessDecision.ALLOW
                if record.outcome == AgentActionOutcome.ALLOW
                else AccessDecision.DENY
            ),
            reason="; ".join(record.reasons),
            policy_version="tool-runtime-v1",
            metadata={
                "tool_name": record.tool_name,
                "status": record.status,
                "request_hash": record.request_hash,
                "approval_id": record.approval_id,
            },
        )
