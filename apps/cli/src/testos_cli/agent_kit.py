"""One pinned, operator-approved action shared by local stdio clients."""

import asyncio
import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, get_args

import typer
from testos_contracts import AgentActionRequest, HumanApproval
from testos_policy import agent_request_hash

from . import data_check, local_retest, state_check
from .agent_profiles import profiles
from .guided import Reads
from .local_retest import read, write
from .project_scan import fingerprint

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]
PlanFormat = Literal[
    "agent-plan/1",
    "agent-plan/2",
    "agent-plan/3",
    "agent-plan/4",
    "agent-plan/5",
    "agent-plan/6",
    "agent-plan/7",
    "agent-plan/8",
    "agent-plan/9",
    "agent-plan/10",
]
PLAN_FORMATS = get_args(PlanFormat)

TOOL = "run_test"
DISCOVERY: Row = {
    "type": "object",
    "properties": {"brief": {"type": "boolean"}},
    "additionalProperties": False,
}
ERRORS = (*state_check.ERRORS, typer.BadParameter, RuntimeError)


def request(ticket: Row) -> AgentActionRequest:
    return local_retest.request(ticket["scope"], fingerprint(ticket), ticket["plan_pin"], TOOL)


def runner(kind: str) -> Any:
    if kind == "check-pack/1":
        from . import check_pack

        return check_pack
    if kind == "trace-check/1":
        from . import trace_check

        return trace_check
    if kind in PLAN_FORMATS:
        from . import agent_plan

        return agent_plan
    if kind in ("state-check/1", "state-check/2", "state-check/3"):
        return state_check
    if kind == "data-check/1":
        return data_check
    raise ValueError("Unknown plan type")


def agent_kit(
    plan: Path,
    session: Path,
    approve: str | None = None,
    previous: Path | None = None,
    previous_sha: str | None = None,
) -> None:
    """Preview then issue a single test. --previous points to a prior kit's result folder."""
    typer.echo(json.dumps(issue(plan, session, approve, previous, previous_sha)))


def issue(
    plan: Path,
    session: Path,
    approve: str | None,
    previous: Path | None,
    previous_sha: str | None,
    *,
    snippets: bool = True,
) -> Row:
    try:
        root = session.absolute()
        plan = plan.absolute()
        previous = previous.absolute() if previous else None
        if root.resolve() != root or root.exists() or not root.parent.is_dir():
            raise ValueError("Use a fresh session")
        engine = runner(read(plan).get("format", "data-check/1"))
        preview = engine.perform(plan, root / "result", None, previous, previous_sha)
        ticket = dict(
            format=preview["format"],
            plan=str(plan),
            plan_pin=preview["digest"],
            scope=fingerprint(str(root)),
            previous=str(previous) if previous else None,
            previous_sha=previous_sha,
        )
        if preview["format"] in (*PLAN_FORMATS, "check-pack/1"):
            ticket["methods"] = preview["order"]
        pin = agent_request_hash(request(ticket))
        if approve is None:
            return dict(
                status="PREVIEW",
                approval_digest=pin,
                attempts=1,
                minutes=local_retest.MINUTES,
                verification=preview,
                sends="counts, change positions, gate and receipt digest",
            )
        if pin != approve:
            raise ValueError("Scope changed")
        auth = local_retest.operator_approval(pin, "Operator approved one exact TestOS check.")
        envelope = dict(ticket=ticket, approval=auth.model_dump(mode="json"))
        root.mkdir(mode=0o700)
        write(root / "grant.json", envelope)
        if snippets:
            profiles(root, ["agent-serve", str(root), fingerprint(envelope)])
        return dict(
            status="APPROVED",
            attempts=1,
            expires=auth.expires_at.isoformat(),
            configs=["codex.toml", "workbuddy.json", "openclaw.json"] if snippets else [],
            prompt="Inspect the test, run it once if available, then retrieve the result. "
            "Report evidence, suggest a minimal fix on BLOCK and wait for retest approval.",
        )
    except ERRORS as exc:
        raise typer.BadParameter("Check plan, original result, approval and fresh session") from exc


def agent_retest(session: Path, destination: Path, approve: str | None = None) -> None:
    """Reopen a completed local kit and preview a separate, linked approval."""
    try:
        root = session.absolute()
        prior = Session(root, fingerprint(read(root / "grant.json")))
        result = prior.result()
        if result["state"] != "COMPLETED":
            raise ValueError("Prior check did not complete")
        plan = Path(prior.ticket["plan"])
        if plan.parent != plan.parent.resolve(strict=True):
            raise ValueError("Moved project")
    except ERRORS as exc:
        raise typer.BadParameter("Use a complete, unchanged local kit") from exc
    agent_kit(plan, destination, approve, prior.folder, result["receipt"])


def public(report: Row) -> Row:
    """Project only measured counts and indexes, never input values, filenames or logs."""
    facts = report["facts"]
    result: Row = dict(
        gate=report["gate"],
        release="UNDECIDED",
        receipt=fingerprint(report),
    )
    if "difference" in facts:
        result["difference"] = facts["difference"]
    if "job" in facts:
        job = facts["job"]
        result["job"] = {
            k: job[k]
            for k in (
                "exit",
                "cleanup",
                "entries",
                "expected_entries",
                "output_present",
                "input_unchanged",
                "sources_unchanged",
                "script_unchanged",
            )
            if k in job
        }
    if "api" in facts:
        result["steps"] = [step["status"] for step in facts["api"].get("steps", [])]
    if "pack" in facts:
        result["pack"] = facts["pack"]
        result["failed_checks"] = [c["index"] for c in facts["pack"] if c["gate"] == "BLOCK"]
    if "checks" in facts:
        result["failed_checks"] = [
            i for i, check in enumerate(facts["checks"], 1) if check["passed"] is not True
        ]
    result.update(state_counts(facts))
    if "trace" in facts:
        result["trace"] = facts["trace"]
    if "batch" in facts:
        result["batch"] = facts["batch"]
    if "replay" in facts:
        result["replay"] = state_counts(facts["replay"])
    if "stages" in facts:
        result["stages"] = facts["stages"]
    return result


def state_counts(facts: Row) -> Row:
    counts: Row = {}
    if "files" in facts:
        counts["files"] = {k: len(facts["files"][k]) for k in ("added", "removed", "changed")}
    if "possible_moves" in facts:
        counts["possible_moves"] = len(facts["possible_moves"])
    if "file_details" in facts:
        counts["file_changes"] = {
            kind: sum(row["change"] == kind for row in facts["file_details"])
            for kind in ("modified", "appended", "truncated")
        }
        counts["omitted_file_details"] = facts["omitted_file_details"]
    if "database" in facts:
        db = facts["database"]
        counts["database"] = dict(
            same_schema=db["same_schema"],
            foreign_key_violations=db["foreign_key_violations"],
            tables=list(db["tables"].values()),
        )
    return counts


class Session:
    def __init__(self, root: Path, grant: str) -> None:
        self.root = root
        self.folder = root / "result"
        self.grant = grant
        envelope = read(root / "grant.json")
        self.ticket = envelope["ticket"]
        self.auth = HumanApproval.model_validate(envelope["approval"])
        self.req = request(self.ticket)
        self.engine = runner(self.ticket["format"])
        self.status()

    def status(self) -> Row:
        if (
            self.ticket["scope"] != fingerprint(str(self.root))
            or fingerprint(read(self.root / "grant.json")) != self.grant
        ):
            raise ValueError("Grant changed")
        return local_retest.reconcile(self.root, self.auth, self.req, TOOL)

    def inspect(self) -> Row:
        return dict(
            state=self.status()["state"],
            plan=self.ticket["plan_pin"],
            check=self.ticket["format"],
            methods=self.ticket.get("methods", [self.ticket["format"]]),
            previous=self.ticket["previous_sha"],
            attempts=1,
            expires=self.auth.expires_at.isoformat(),
        )

    def verify(self, sha: str) -> Row:
        if self.ticket["previous_sha"]:
            self.engine.verified(Path(self.ticket["previous"]), self.ticket["previous_sha"])
        record = self.engine.verified(self.folder, sha)
        report = read(self.folder / "receipt.json")
        if fingerprint(record) != self.ticket["plan_pin"] or fingerprint(report) != sha:
            raise ValueError("Evidence changed")
        return public(report)

    def result(self) -> Row:
        state = self.status()
        if state["state"] != "COMPLETED":
            return state
        result = self.verify(state["result"]["receipt"])
        if result != state["result"]:
            raise ValueError("Unmatched tool output")
        return dict(state="COMPLETED", **result)

    def run(self, *, require_fresh: bool = False) -> Row:
        def check() -> Row:
            t = self.ticket
            report = self.engine.perform(
                Path(t["plan"]),
                self.folder,
                t["plan_pin"],
                Path(t["previous"]) if t["previous"] else None,
                t["previous_sha"],
            )
            return self.verify(report["digest"])

        executed = None
        if self.status()["state"] == "AVAILABLE":
            executed = local_retest.execute_once(self.root, self.req, self.auth, TOOL, check)
        if require_fresh and (not executed or not executed.get("receipt")):
            raise ValueError("No fresh execution receipt")
        return self.result()


async def serve(session: "Session | Connection", *, role: str = "", scope: str = "") -> None:
    from . import agent_handoff

    if role or scope:
        if isinstance(session, Session):
            raise ValueError("Connection required")
        agent_handoff.validate(session, role, scope)
    from mcp import types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server

    server: Server[Any] = Server("TestOS")
    descriptions = {
        "inspect_test": "Check the authorized scope, expiry and previous test fingerprint.",
        TOOL: "Run the one approved check. Further calls only retrieve saved evidence.",
        "test_result": (
            "Read verified results. receipt identifies this run. On retest, parent identifies "
            "the prior run. previous_result gives its verified gate and failure diagnosis. "
            "Never use a current receipt as the parent."
        ),
    }
    schemas: dict[str, Row] = {}
    handlers = {"inspect_test": session.inspect, "test_result": session.result}
    if not isinstance(session, Session):
        descriptions["inspect_project"] = (
            "For open requests use brief=true for focus, history and up to eight actions. "
            "Omit brief for full options, evidence requirements and recipes. "
            "Select guide.actions by goal, prerequisites, cost and permissions. Pass the "
            "chosen arguments to propose_test_plan, supplying missing recipe details only "
            "from independent requirements. Check guide.pack for evidence. Never self-approve."
        )
        schemas["inspect_project"] = DISCOVERY
        handlers["inspect_project"] = session.inspect_project
        handlers["list_capabilities"] = session.list_capabilities
        handlers["analyze_changes"] = session.analyze_changes
        from .agent_proposal import PROPOSAL

        schemas["propose_test_plan"] = PROPOSAL
        handlers["propose_test_plan"] = session.propose_test_plan
        handlers["propose_retest"] = session.propose_retest
        if not role or "test_result" in agent_handoff.TOOLS[role]:
            schemas["propose_retest"] = {
                "type": "object",
                "properties": {"include_result": {"type": "boolean"}},
                "additionalProperties": False,
            }
        descriptions["propose_retest"] = (
            "Use include_result=true to read the verified result and request a retest draft "
            "on BLOCK in one call. No approval or execution. Read-only review uses test_result."
        )
        descriptions["propose_test_plan"] = (
            "If the user requests the default project suite, propose objective project "
            "directly. For an unknown scope discover options with inspect_project first. "
            "For a complete action, pass only its pick from guide.actions. "
            "When extra inputs are needed use explicit arguments instead. "
            "For multi-step API writes follow inspect_project.guide.journey. Prefer its inline "
            "recipe with a catalog asset for numeric examples without a draft file. "
            "For a documented behavior use inspect_project.guide.contract to draft public "
            "testos-rule.json in the workspace, then propose objective contract. "
            "Use inspect_project.guide choices. Use examples with a target index to propose "
            "boundary inputs without test files. Use reuse with a verified template asset. "
            "Use changes for affected tests or requirement with a 1-based local rule index. "
            "Use flow to inspect an API catalog, then choose ordered operation numbers. "
            "Use websocket, grpc, mongodb or docker for one approved local observation. "
            "Use rabbitmq for queue counters or kafka for one partition and optional lag. "
            "For guide.pack choose observed checks by index with objective pack, asset and "
            "operations. Required checks are always included. Refresh stale evidence first. "
            "Use trace for an operator's local trace-check plan, including offline motion, "
            "MuJoCo, resource growth, API shapes and idempotency. Use transfer for linked debits "
            "and credits or recovery for isolated SQLite fault replay within a trace plan. "
            "Use delivery_sources with guide.delivery_sources asset and six 1-based positions "
            "in operations to preview live readers. If labels were shared, infer positions from "
            "them and the user goal. Otherwise ask. Never guess ambiguous mappings. "
            "Use delivery for four closed exports keyed by operation or outage for a private "
            "worker fault rehearsal. Neither contacts live services. "
            "Use queue for a configured Redis completion log or eventual for a state change. "
            "For live PostgreSQL/MySQL or concurrent writes use sequence. Read its catalog "
            "and candidates, choose operations and optionally a 1-based parallel_step "
            "for duplicate submissions. Never infer permission from a suggestion. "
            "Use discover then expand or interact for observed pages and reversible actions. "
            "For expand/interact inspect catalog first, then pass a subset of its indexes in "
            "operations with asset=source to narrow the next proposal before review. "
            "For regression choose a verified asset ID. Ask the operator to open TestOS-Review "
            "to supply local inputs and review. Never executes or approves."
        )
        descriptions["list_capabilities"] = (
            "List capabilities, inputs, permissions, possible effects, evidence "
            "and recovery. Never authorize a run from this metadata."
        )
        descriptions["analyze_changes"] = (
            "Read the regression selection, dependency coverage and fallback reasons since HEAD."
        )
        descriptions[TOOL] = (
            "Inspect the active test first. Run that one approval or return its receipt."
        )
    if role:
        allowed = agent_handoff.TOOLS[role]
        descriptions = {k: v for k, v in descriptions.items() if k in allowed}
        handlers = {k: v for k, v in handlers.items() if k in allowed}
    reads = (
        Reads(session.root, handlers, limit=8)
        if isinstance(session, Session)
        else Reads(session.root, handlers, limit=32, per_tool=32, schemas=schemas)
    )

    @server.list_tools()  # type: ignore[no-untyped-call, untyped-decorator]
    async def tools() -> list[types.Tool]:
        return [
            types.Tool(
                name=name,
                description=note,
                inputSchema=schemas.get(
                    name, dict(type="object", properties={}, additionalProperties=False)
                ),
            )
            for name, note in descriptions.items()
        ]

    lock = threading.Lock()

    def invoke(name: str, arguments: Row) -> Row:
        # A cancelled stdio request must not unlock a still-running worker.
        with lock:
            if role and not isinstance(session, Session):
                agent_handoff.validate(session, role, scope)
            if name == TOOL:
                return session.run()
            result = reads.read(name, arguments)
            if not isinstance(session, Session) and name in {"propose_test_plan", "propose_retest"}:
                from .agent_review import remember

                if role:
                    agent_handoff.validate(session, role, scope)
                remember(session, name, arguments, result, reads.last_audit)
            return result

    @server.call_tool()  # type: ignore[untyped-decorator]
    async def call(name: str, arguments: Row) -> list[types.TextContent]:
        try:
            if (arguments and name not in schemas) or name not in descriptions:
                raise ValueError("No caller input allowed")
            outcome = await asyncio.to_thread(invoke, name, arguments)
        except ERRORS:
            outcome = dict(state="UNVERIFIED", gate="INCONCLUSIVE", release="UNDECIDED")
        return [types.TextContent(type="text", text=json.dumps(outcome))]

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def agent_serve(session: Path, grant: str) -> None:
    """Start the fixed stdio endpoint specified by an approved agent kit."""
    try:
        asyncio.run(serve(Session(session.absolute(), grant)))
    except ImportError as exc:
        raise typer.BadParameter("Install testos-cli[mcp]") from exc
    except ERRORS as exc:
        raise typer.BadParameter("Invalid or changed agent kit") from exc
