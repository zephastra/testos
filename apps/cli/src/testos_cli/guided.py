"""Session-scoped reads. No command, path, URL or approval supplied by the model."""

import ast
import json
import os
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from uuid import uuid4

from testos_contracts import (
    AccessContext,
    AgentActionRequest,
    AgentCapability,
    AgentProfile,
    CapabilityLevel,
    ExecutionBudget,
    ObjectGrant,
    Permission,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    ToolDefinition,
    ToolInvocation,
)
from testos_policy import AgentBudget, ToolExecutor

Row = dict[str, Any]


def audit_path(path: Path) -> Path:
    """Keep portable relative audit IDs even on Windows with long profile names."""
    if (
        os.name == "nt"
        and path.is_absolute()
        and len(path.drive) == 2
        and ".." not in path.parts
        and len(str(path)) >= 240
    ):
        return Path("\\\\?\\" + str(path))
    return path


class Reads:
    def __init__(
        self,
        root: Path,
        tools: dict[str, Callable[..., Row]],
        *,
        limit: int = 2,
        per_tool: int = 1,
        schemas: dict[str, Row] | None = None,
    ) -> None:
        self.id = uuid4().hex
        self.folder = root / "agent-audit" / self.id
        audit_path(self.folder).mkdir(parents=True)
        self.trace: list[str] = []
        self.executor = ToolExecutor(AgentBudget(ExecutionBudget(max_tool_calls=limit)))
        self.resource = ResourceRef(kind=ResourceKind.SCENARIO, id=self.id, tenant_id="local")
        self.profile = AgentProfile(
            id=self.id,
            tenant_id="local",
            principal_id="planner",
            capabilities={AgentCapability.SCENARIO_READ: CapabilityLevel.ALLOW},
        )
        self.context = AccessContext(
            tenant_id="local",
            principal_id="planner",
            principal_kind=PrincipalKind.AGENT,
            roles=frozenset({"agent"}),
            object_grants=frozenset(
                {
                    ObjectGrant(
                        resource=self.resource,
                        principal_id="planner",
                        permissions=frozenset({Permission.SCENARIO_READ}),
                    )
                }
            ),
        )
        self.tools = tools
        self.result: Row = {}
        for name in tools:
            self.executor.register(
                ToolDefinition(
                    name=name,
                    enabled=True,
                    max_calls_per_session=per_tool,
                    capability=AgentCapability.SCENARIO_READ,
                    required_permission=Permission.SCENARIO_READ,
                    parameter_schema=(schemas or {}).get(
                        name,
                        {
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                    ),
                ),
                self.handle,
            )

    def handle(self, invocation: ToolInvocation, context: AccessContext) -> Row:
        self.result = self.tools[invocation.tool_name](**invocation.arguments)
        return self.result

    def read(self, name: str, arguments: Row | None = None) -> Row:
        ident = uuid4().hex
        self.result = {}
        record = self.executor.execute(
            ToolInvocation(
                invocation_id=ident,
                arguments=arguments or {},
                tool_name=name if name in self.tools else "unsupported",
                request=AgentActionRequest(
                    request_id=ident,
                    agent_principal_id="planner",
                    capability=AgentCapability.SCENARIO_READ,
                    resource=self.resource,
                ),
            ),
            self.profile,
            self.context,
        )
        audit = self.executor.audit_event(record)
        with audit_path(self.folder / (ident + ".json")).open("x", encoding="utf8") as output:
            json.dump(
                {"record": record.model_dump(mode="json"), "audit": audit.model_dump(mode="json")},
                output,
            )
        if record.status != "SUCCEEDED":
            raise ValueError("Tool denied or budget exhausted")
        self.last_audit = self.folder / (ident + ".json")
        self.trace.append(name)
        return self.result


def planning_reads(root: Path) -> Reads:
    return Reads(
        root,
        {
            "list_drivers": lambda: {
                "playwright_module": find_spec("playwright") is not None,
                "pytest_module": find_spec("pytest") is not None,
                "runtime_verified": False,
            },
            "read_limits": lambda: {
                "ui": "http loopback only, selected GET pages and toggles",
                "suite": "desktop project, pinned plan only",
                "remote": "approved team assets only",
                "form_submission": False,
                "release_authority": False,
            },
        },
    )


def review_files(files: dict[str, bytes]) -> Row:
    issues: list[Row] = []
    count = 0
    for name, raw in files.items():
        if not name.lower().endswith((".py", ".json")):
            continue
        count += 1
        try:
            if name.lower().endswith(".py"):
                ast.parse(raw, filename=name)
            else:
                json.loads(raw)
        except (SyntaxError, ValueError, RecursionError) as exc:
            issues.append(
                {"file": name, "line": getattr(exc, "lineno", None), "kind": type(exc).__name__}
            )
    return {"checked": count, "issues": issues[:50], "total": len(issues)}
