"""Stable, project-scoped stdio link. Only the local operator can publish a new grant."""

import asyncio
import csv
import io
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer

from . import agent_kit, data_check, professional
from .agent_profiles import installed_launcher, profiles
from .local_retest import read, write
from .project_history import publish_pointer
from .project_scan import fingerprint

Row = dict[str, Any]
LINK = "connection.json"
CLIENTS = {"codex": "codex.toml", "workbuddy": "workbuddy.json", "openclaw": "openclaw.json"}


def directory(connection: Path | None) -> Path:
    root = (connection or Path.home() / ".testos" / "alpha").absolute()
    if root.resolve() != root:
        raise ValueError("Use a private folder without redirects")
    return root


def project_link(project: Path) -> Path:
    return directory(
        Path.home() / ".testos" / "links" / fingerprint(str(project.resolve(strict=True)))
    )


def selected(path: Path | None, project: Path | None) -> "Connection":
    if project is None:
        return operator(path)
    if path is not None:
        raise ValueError("Choose a named link or project")
    link = operator(project_link(project))
    if link.bound_project() != project.resolve(strict=True):
        raise ValueError("Project mismatch")
    return link


def start(root: Path, project: Path | None) -> None:
    if project and (not project.is_dir() or root.is_relative_to(project.resolve())):
        raise ValueError("Keep approvals outside the project")
    root.mkdir(mode=0o700, parents=True)
    if project is None:
        project = root / "sample"
        project.mkdir()
        for name, rows in (("expected", "A,15\nB,30"), ("actual", "A,30\nB,15")):
            with (project / (name + ".csv")).open("x", encoding="utf8") as stream:
                stream.write("region,total\n" + rows + "\n")
        write(
            project / "testos.json",
            dict(
                reference="expected.csv",
                export="actual.csv",
                rules=dict(
                    kind="csv-export",
                    columns={"region": "string", "total": "integer"},
                    unique=["region"],
                ),
            ),
        )
    info = dict(format="agent-link/1", id=uuid4().hex, project=str(project.resolve()))
    write(root / LINK, info)
    profiles(root, ["agent-link-serve", str(root), fingerprint(info)])


def trace_findings(facts: Row) -> Row:
    """Expose only known measurement categories, never operation IDs or payloads."""
    from .delivery_check import CONSUMER_ERRORS, SOURCES, VIOLATIONS, handoff_issues

    if "sources" in facts and "operations" in facts:
        issues = {}
        for source in SOURCES:
            summary = facts["sources"].get(source, {})
            problems = [k for k in VIOLATIONS if summary.get(k)]
            if summary.get("complete") is not True:
                problems.append("incomplete_window")
            if problems:
                issues[source] = problems
        for mode, counts in facts.get("retained", {}).items():
            if mode in ("rabbitmq", "kafka"):
                if counts.get("before") != 0:
                    issues[mode] = ["nonempty_baseline"]
                elif counts.get("after") != facts["operations"]:
                    issues[mode] = ["retained_count_mismatch"]
        for mode, log in facts.get("consumers", {}).items():
            problems = [k for k in CONSUMER_ERRORS if log.get(k)]
            if not log.get("complete"):
                problems.append("incomplete_window")
            if problems and mode in ("rabbitmq", "kafka"):
                issues[mode + "_consumer"] = problems
        if "sequence" in facts:
            issues["sequence"] = [k for k in ("early", "unresolved") if facts["sequence"].get(k)]
            if not issues["sequence"]:
                del issues["sequence"]
        detail: Row = {}
        if "handoffs" in facts:
            detail["handoffs"] = [
                dict(index=index, source=row["source"], target=row["target"], **problems_by_step)
                for index, row in enumerate(facts["handoffs"], 1)
                if row["source"] in SOURCES
                and row["target"] in SOURCES
                and (problems_by_step := handoff_issues(row))
            ]
        summaries = {name: facts["sources"].get(name, {}) for name in SOURCES}
        summaries.update(
            {
                name + "_consumer": log
                for name, log in facts.get("consumers", {}).items()
                if name in ("rabbitmq", "kafka")
            }
        )
        for source, summary in summaries.items():
            positions = summary.get("positions")
            if not isinstance(positions, dict):
                continue
            for key in issues.get(source, []):
                steps = positions.get(key)
                if (
                    key in (*VIOLATIONS, *CONSUMER_ERRORS)
                    and key != "unexpected"
                    and isinstance(steps, list)
                    and steps
                    and len(steps) <= facts["operations"]
                    and all(type(i) is int and 1 <= i <= facts["operations"] for i in steps)
                    and steps == sorted(set(steps))
                ):
                    detail.setdefault("positions", {}).setdefault(source, {})[key] = steps
        if "sequence" in issues and "edges" in facts["sequence"]:
            seq = facts["sequence"]
            detail["dependencies"] = {
                key: [seq["edges"][i - 1] for i in seq[key]][:12] for key in issues["sequence"]
            }
        return dict(method="delivery", category="delivery_mismatch", sources=issues, **detail)
    trials = facts.get("trials", [])
    if trials and "checkpoint" in trials[0]:
        return dict(
            method="recovery",
            category="transaction_recovery_mismatch",
            checkpoints=[i for i, t in enumerate(trials, 1) if not t["checkpoint"]],
            extra=[i for i, t in enumerate(trials, 1) if t["final"].get("extra_legs")],
            missing=[i for i, t in enumerate(trials, 1) if t["final"].get("missing_legs")],
            balances=[i for i, t in enumerate(trials, 1) if t["final"].get("after_mismatches")],
        )
    if trials and "injected" in trials[0]:
        return dict(
            method="outage",
            category="worker_recovery_mismatch",
            duplicate=[i for i, t in enumerate(trials, 1) if t["effects"] > 1],
            lost=[i for i, t in enumerate(trials, 1) if not t["effects"]],
            missed_probe=[i for i, t in enumerate(trials, 1) if t["probe"] != 1],
        )
    return {}


def explain(report: Row) -> Row:
    """Only refer to approved stage and assertion positions, never raw input values."""
    from .monitors import is_monitor

    if report["gate"] == "PASS":
        return dict(category="approved_checks_passed", unrun=[])
    stages = report.get("stages", [])
    unrun = [s["kind"] for s in stages if s["gate"] == "NOT_RUN"]
    for stage in stages:
        kind = stage["kind"]
        if stage["gate"] in ("PASS", "NOT_RUN"):
            continue
        detail: Row = dict(method=kind, category="incomplete_evidence", unrun=unrun)
        if is_monitor(kind):
            detail.update(reason=stage["reason"], failed_limits=stage["failed_limits"])
            if stage["gate"] == "BLOCK":
                detail["category"] = "observation_mismatch"
        elif kind in ("rabbitmq", "kafka"):
            detail.update(reason=stage["reason"], failed_limits=stage["failed_limits"])
            if stage["gate"] == "BLOCK":
                detail["category"] = "broker_threshold"
        elif kind in ("queue", "eventual"):
            detail.update(reason=stage["reason"], observations=stage["observations"])
            if stage["gate"] == "BLOCK":
                detail["category"] = "delivery_mismatch"
        elif kind == "flow":
            if stage["recovery"] not in ("RESTORED", "UNCHANGED"):
                detail["category"] = "recovery_required"
            for step in stage["steps"]:
                if step["status"] != "PASS":
                    detail.update(step=step["step"], reason=step.get("reason", "incomplete"))
                    if "correlation" in step:
                        detail.update(action=step["action"], observations=step["correlation"])
                    if "calls" in step or "correlation" in step:
                        detail["checks"] = dict(
                            http_statuses=[
                                c["http_status"]
                                for c in step.get("calls", [])
                                if "http_status" in c
                            ],
                            database_matched=bool(step.get("tables"))
                            and all(table["matched"] for table in step["tables"]),
                            files_unchanged=not any(step["files"].values())
                            if "files" in step
                            else None,
                        )
                    if "observer" in step:
                        detail.update(
                            observer=step["observer"]["mode"],
                            failed_limits=step["observer"]["failed_limits"],
                        )
                    if "calls" in step:
                        detail["failed_tables"] = [
                            r["table"] for r in step.get("tables", []) if not r["matched"]
                        ]
                        detail["differences"] = [
                            r for r in step.get("tables", []) if not r["matched"]
                        ]
                        if "batch" in step:
                            detail["concurrent_requests"] = step["batch"]["workers"]
                            detail["overlap_observed"] = step["batch"]["overlap_ns"] > 0
                    if detail["category"] != "recovery_required" and step["status"] == "BLOCK":
                        detail["category"] = "independent_check_failed"
                    break
        elif kind == "api":
            for step in stage["steps"]:
                if step["status"] != "PASS":
                    detail.update(
                        step=step["step"],
                        category="api_contract" if step["status"] == "BLOCK" else "api_observation",
                    )
                    break
        elif kind == "contract":
            detail.update(
                category="rule_mismatch" if stage["gate"] == "BLOCK" else "incomplete_rule",
                failure_positions=stage["failures"],
                scope=stage["scope"],
            )
        elif kind == "examples":
            detail.update(
                category="example_mismatch" if stage["gate"] == "BLOCK" else "incomplete_examples",
                failure_positions=stage["failures"],
            )
        elif kind == "project":
            if "failures" in stage:
                detail["failure_positions"] = stage["failures"]
            detail["category"] = "failed_test" if stage["failed_cases"] else "incomplete_suite"
        elif kind == "ui":
            detail["category"] = (
                "review_findings" if stage["findings"] else "incomplete_page_observations"
            )
        elif kind in ("load", "series"):
            if stage.get("response") == "FAIL":
                detail["category"] = "response_check"
            elif stage.get("performance") == "FAIL":
                detail["category"] = "latency_objective"
            elif stage["gate"] == "BLOCK":
                detail["category"] = "segment_failure"
            elif stage.get("p95_target_ms") is None and (
                stage.get("response") == "PASS"
                or (
                    stage.get("complete")
                    and all(s["response"] == "PASS" for s in stage["segments"])
                )
            ):
                detail["category"] = "latency_not_assessed"
        elif stage.get("recovery") not in ("RESTORED", "UNCHANGED", "UNMANAGED"):
            detail["category"] = "recovery_required"
        elif stage["gate"] == "BLOCK":
            detail["category"] = "independent_check_failed"
        return detail
    category = "incomplete_evidence"
    if report["gate"] == "INCONCLUSIVE":
        rows = report.get(
            "pack", [{"index": 1, "gate": "INCONCLUSIVE", "facts": report.get("trace", {})}]
        )
        unresolved = []
        for row in rows:
            if row["gate"] != "INCONCLUSIVE":
                continue
            facts = row["facts"]
            if facts.get("complete") and facts.get("handoffs"):
                gaps = trace_findings(facts).get("handoffs", [])
                if gaps:
                    unresolved.append(dict(index=row["index"], handoffs=gaps))
        if unresolved:
            return dict(category="incomplete_evidence", unrun=unrun, details=unresolved)
    if report["gate"] == "BLOCK":
        if "pack" in report:
            details = [
                dict(index=c["index"], **finding)
                for c in report["pack"]
                if c["gate"] == "BLOCK" and (finding := trace_findings(c["facts"]))
            ]
            return dict(
                category="pack_mismatch",
                checks=report["failed_checks"],
                unrun=unrun,
                **({"details": details} if details else {}),
            )
        if "difference" in report:
            category = "record_difference"
        elif "trace" in report:
            trace = report["trace"]
            if finding := trace_findings(trace):
                return dict(finding, unrun=unrun)
            if "failed_cases" in trace:
                return dict(
                    category="simulation_mismatch", unrun=unrun, failed_cases=trace["failed_cases"]
                )
            if "mismatches" in trace:
                return dict(category="reconciliation_mismatch", unrun=unrun, first=trace["first"])
            if "slow_streak" in trace:
                return dict(
                    category="sustained_latency", unrun=unrun, slow_streak=trace["slow_streak"]
                )
            if "first_contact_tick" in trace:
                return dict(
                    category="simulation_mismatch",
                    unrun=unrun,
                    first_violation=trace["first_contact_tick"],
                    contacts=trace["contacts"],
                    final_error_um=trace["final_error_um"],
                    missed_deadline=trace["missed_deadline"],
                    peak_mm_s=trace["peak_mm_s"],
                )
            if "rss_growth_bytes" in trace:
                return dict(
                    category="resource_limit",
                    unrun=unrun,
                    rss_growth_bytes=trace["rss_growth_bytes"],
                    thread_growth=trace["thread_growth"],
                    handle_growth=trace["handle_growth"],
                )
            if "collision_steps" in trace:
                return dict(
                    category="simulation_deviation",
                    unrun=unrun,
                    first_violation=trace["first_violation"],
                )
            if "inconsistent_results" in trace:
                return dict(category="idempotency_mismatch", unrun=unrun)
            if "removed" in trace:
                return dict(category="api_shape_change", unrun=unrun)
            category = (
                "out_of_order_delivery"
                if report["trace"].get("reordered_streams")
                else "trace_limit_or_delivery_failure"
            )
        elif "database" in report or "files" in report:
            category = "state_difference"
        elif "job" in report:
            category = "job_failure"
        else:
            category = "failed_check"
    return dict(category=category, unrun=unrun)


def guidance(report: Row) -> Row:
    if report.get("state") != "COMPLETED":
        return report
    if report["gate"] == "BLOCK":
        if "difference" in report:
            action = "Compare rows by key. Fix the producer and preserve the reference."
        elif "database" in report or "files" in report:
            action = "Inspect local state and integrity changes. Preserve the baseline."
            states = [report, report.get("replay", {})]
            if any(
                t.get("equal_count_mismatch")
                for s in states
                for t in s.get("database", {}).get("tables", [])
            ):
                action += (
                    " Row counts match but keys or values differ."
                    " Check migration mapping and replay by key."
                )
            if any(s.get("possible_moves") for s in states):
                action += (
                    " Compare removed and added paths with identical content in the local receipt."
                )
        else:
            action = "Review failed checks and execution status. Preserve the criteria."
        action += " Then ask the operator to run testos recheck --confirm."
    elif report["gate"] == "PASS":
        action = "Only the approved check passed. Report the receipt and remaining gaps."
    else:
        action = "Evidence is incomplete. Review the local run before requesting another approval."
    diagnostic = explain(report)
    if "method" in diagnostic and report["gate"] == "BLOCK":
        action = (
            f"Inspect {diagnostic['method']} evidence for {diagnostic['category']}. "
            "Fix the implementation, preserve the checks, then ask for testos recheck --confirm."
        )
    if diagnostic.get("failure_positions"):
        action = (
            "Inspect the repeated assertion and observed dependencies. The operator can "
            "resolve local paths with testos repair-context. Preserve tests and request a recheck."
        )
    if diagnostic.get("method") == "examples":
        action = (
            "Review the reported sample positions with testos repair-context locally. "
            "Preserve the public expected results and request propose_retest after a fix."
        )
    if diagnostic.get("method") == "contract":
        action = (
            "Check the cited requirement and mismatched positions locally with repair-context. "
            "Preserve the original expectations and request propose_retest after a fix."
            if report["gate"] == "BLOCK"
            else "Resolve missing observations before retesting. Business behavior is unverified."
        )
    if diagnostic.get("method") == "flow":
        if diagnostic["category"] == "recovery_required":
            action = (
                "Stop. Ask the operator to restore the approved environment and verify "
                "its baseline before proposing a retest."
            )
            if "observations" in diagnostic:
                action += (
                    " Trace the linked action using its database, delivery and cache evidence. "
                    "Preserve the approved ID, thresholds and checks."
                )
        elif diagnostic.get("observations") is not None:
            action = (
                "Inspect the indicated action and the closed batch counts. Keep the reviewed "
                "ID, deadlines and expected effects fixed. After a fix call propose_retest."
                if report["gate"] == "BLOCK"
                else "Restore the observer and confirm a complete batch before retrying."
            )
        elif diagnostic.get("reason") == "no_overlap":
            action = "No overlapping requests were measured. No concurrency claim is supported."
        elif report["gate"] == "BLOCK":
            action = (
                "Check the failed step and table positions. Preserve the independent checks, "
                "then use propose_retest and wait for the operator to open TestOS-Review."
            )
    if diagnostic.get("category") == "independent_check_failed" and diagnostic.get("differences"):
        action = (
            "Compare the failed step's persisted effects against its approved rows. "
            "Check transaction and mapping logic even if HTTP succeeded. Preserve the "
            "expected effects. After a fix call propose_retest and wait for approval."
        )
    return dict(report, diagnostic=diagnostic, next_step=action)


class Connection:
    def __init__(self, root: Path, pin: str) -> None:
        self.root, self.pin = root, pin
        self.seen: str | None = None
        self.project = self.bound_project()

    def bound_project(self) -> Path:
        info = read(self.root / LINK)
        path = Path(info["project"])
        if (
            info["format"] != "agent-link/1"
            or fingerprint(info) != self.pin
            or path.resolve(strict=True) != path
            or not path.is_dir()
        ):
            raise ValueError("Connection changed")
        return path

    def propose_test_plan(
        self,
        objective: str = "auto",
        get_step: int | None = None,
        operations: list[int] | None = None,
        asset: str | None = None,
        parallel_step: int | None = None,
        rule: int | None = None,
        target: int | None = None,
        recipe: str | None = None,
        pick: str | None = None,
    ) -> Row:
        from .agent_proposal import selection

        return selection(
            self, objective, get_step, operations, asset, parallel_step, rule, target, recipe, pick
        )[0]

    def analyze_changes(self) -> Row:
        from .project_center import analyze

        return analyze(self.bound_project(), self, regressions=True)

    def list_capabilities(self) -> Row:
        from .capability_catalog import describe
        from .project_insights import capabilities

        catalog = describe(self.bound_project())
        available = capabilities()
        return dict(
            formats=[
                *agent_kit.PLAN_FORMATS,
                "data-check/1",
                "state-check/1",
                "state-check/2",
                "state-check/3",
                "trace-check/1",
                "check-pack/1",
            ],
            methods=[item["id"] for item in catalog],
            capabilities=catalog,
            detected={k: available[k] for k in ("git", "node", "pytest", "k6", "playwright")},
            runtime_verified=False,
            execution="NOT_RUN",
            release_authority=False,
            limits=dict(
                local_only=True,
                operator_approval=True,
                attempts=1,
                api_gets=8,
                managed_api_steps=8,
                observation_samples=50,
                observation_ms=10000,
                sequence_workers=4,
                sequence_requests=12,
                fixed_ui_pages=8,
                max_users=5,
                max_soak_segments=4,
            ),
        )

    def inspect_project(self, brief: bool = False) -> Row:
        from .agent_memory import review
        from .local_plan import Discovery

        project = self.bound_project()
        capture = Discovery()
        inventory = professional.inspect(project, include_signals=True, capture=capture)
        from .capability_catalog import actions, describe, suggestions
        from .delivery_setup import readiness

        memory, _ = review(self)
        entries = describe(project)
        inventory["recommended_checks"] = suggestions(project, inventory, memory, entries)
        from .agent_guide import guide

        inventory["guide"] = guide(self, inventory, memory, capture)
        inventory["guide"]["actions"] = actions(inventory["guide"], entries, self.pin)
        inventory["guide"]["delivery_setup"] = readiness(
            project,
            inventory["signals"]["tools"],
            entries,
            inventory["guide"]["pack"],
            link_pin=self.pin,
        )
        inventory["history"] = dict(
            quality=dict(memory["quality"], changes=memory["quality"]["changes"][-6:]),
            behavior_baselines=memory["behavior_baselines"][-6:],
            templates=memory["templates"][-6:],
            verified=len(memory["runs"]),
            project_defects=memory["project_defects"][:5],
            failure_patterns=memory["failure_patterns"][:5],
            total_patterns=len(memory["failure_patterns"]),
            unverified=memory["unverified"],
            recent=memory["runs"][-5:],
            trends=memory["trends"][-6:],
            rising_costs=memory["rising_costs"][:6],
            regressions=memory["regressions"][-5:],
            total_regressions=len(memory["regressions"]),
        )
        from .agent_guide import compact, focus

        current = self.active()
        inventory["focus"] = focus(
            inventory, current.status()["state"] if current else "NEEDS_APPROVAL"
        )
        if brief:
            return compact(inventory)
        candidates = []
        if (project / "testos.json").is_file():
            candidates.append("review_local_plan")
        if inventory["candidate_gets"]:
            candidates.append("review_api_contract")
        if inventory["tests"]:
            candidates.append("review_project_tests")
        return dict(
            inventory,
            suggestions=candidates,
            next_step="Review the proposed scope, then call inspect_test before running.",
        )

    def propose_retest(self, include_result: bool = False) -> Row:
        current = self.active()
        if not current:
            return dict(state="NEEDS_APPROVAL", execution="NOT_RUN")
        report = current.result()
        if report["state"] != "COMPLETED":
            return dict(state=report["state"], execution="NOT_RUN")
        # A combined read only drafts a retry for a verified failure.
        feedback = self.feedback(current, report) if include_result else None
        if include_result and report["gate"] != "BLOCK":
            return dict(
                state="COMPLETED", result=feedback, execution="NOT_RUN", release="UNDECIDED"
            )
        diagnostic = explain(report)
        recovery = diagnostic["category"] == "recovery_required"
        if recovery and current.ticket["format"] in ("agent-plan/3", "agent-plan/10"):
            from .flow_observer import confirmed

            pin = read(current.folder / "approval.json")["pins"]["flow"]
            if ("observer" in pin or "guard" in pin) and confirmed(
                self.project, pin, read(current.folder / "flow.json")["run"]
            ):
                recovery = False
                diagnostic["external_recovery_confirmed"] = True
        return dict(
            state="RECOVERY_REQUIRED" if recovery else "NEEDS_APPROVAL",
            execution="NOT_RUN",
            release="UNDECIDED",
            original=report["receipt"],
            **({"result": feedback} if include_result else {}),
            prior_gate=report["gate"],
            plan=current.ticket["plan_pin"],
            diagnostic=diagnostic,
            next_step="Resolve recovery before retrying."
            if recovery
            else "Keep the original evidence. Ask the operator to open TestOS-Review.",
        )

    def active(self) -> agent_kit.Session | None:
        self.bound_project()
        pointer = self.root / "active.json"
        if not os.path.lexists(pointer):
            return None
        current = read(pointer)
        if not re.fullmatch("[0-9a-f]{64}", current["id"]):
            raise ValueError("Invalid session")
        session = agent_kit.Session(self.root / current["id"], current["grant"])
        if Path(session.ticket["plan"]).parent != self.project:
            raise ValueError("Wrong project")
        return session

    def inspect(self) -> Row:
        self.seen = None
        current = self.active()
        if not current:
            return dict(
                state="NEEDS_APPROVAL",
                next_step="Ask the operator to review testos approve --confirm.",
            )
        report = current.inspect()
        self.seen = current.grant
        return report

    def feedback(self, current: agent_kit.Session, report: Row) -> Row:
        result = guidance(report)
        # Only disclose the lineage after Session.result has verified both receipts.
        if report.get("receipt") and current.ticket["previous_sha"]:
            from .agent_memory import load_entry

            result["parent"] = current.ticket["previous_sha"]
            previous = Path(current.ticket["previous"])
            if previous.name != "result":
                raise ValueError("Invalid parent receipt")
            _, prior, _ = load_entry(self, previous.parent)
            if prior.get("receipt") != result["parent"] or prior.get("state") != "COMPLETED":
                raise ValueError("Unverified parent receipt")
            result["previous_result"] = dict(
                receipt=result["parent"], gate=prior["gate"], diagnostic=explain(prior)
            )
        if current.ticket["format"] == "agent-plan/10" and report.get("receipt"):
            from .agent_memory import review

            history, _ = review(self)
            entry = next((r for r in history["runs"] if r["receipt"] == report["receipt"]), None)
            if entry:
                for key in ("behavior", "retest_delta", "external_recovery_confirmed"):
                    if key in entry:
                        result[key] = entry[key]
                if entry.get("external_recovery_confirmed"):
                    result["next_step"] = "Recovery verified. Call propose_retest after a fix."
        if result.get("gate") == "BLOCK" and result.get("receipt"):
            if result["diagnostic"]["category"] != "recovery_required" or result.get(
                "external_recovery_confirmed"
            ):
                result["after_fix"] = dict(
                    tool="propose_retest",
                    receipt=result["receipt"],
                    requires_new_approval=True,
                    execution="NOT_RUN",
                )
        return result

    def result(self) -> Row:
        current = self.active()
        return self.feedback(current, current.result()) if current else dict(state="NEEDS_APPROVAL")

    def run(self) -> Row:
        current = self.active()
        if not current or self.seen != current.grant:
            return dict(
                state="INSPECT_FIRST", next_step="Call inspect_test to review the current approval."
            )
        return self.feedback(current, current.run())


def operator(connection: Path | None) -> Connection:
    root = directory(connection)
    return Connection(root, fingerprint(read(root / LINK)))


def csv_recipe(root: Path, reference: str, actual: str, key: str) -> tuple[Row, int, int]:
    for name in (reference, actual):
        if name != Path(name).name or not name.lower().endswith(".csv"):
            raise ValueError("Choose adjacent CSV files")
    sample = data_check.sample(root, reference)
    columns = next(csv.reader(io.StringIO(sample.decode("utf-8-sig")), strict=True), [])
    config = data_check.DataPlan.model_validate(
        dict(
            reference=reference,
            export=actual,
            rules=dict(kind="csv-export", columns=dict.fromkeys(columns, "string"), unique=[key]),
        )
    )
    _, baseline = data_check.observe(sample, config.rules, root)
    if not baseline:
        raise ValueError("Missing reference records")
    data_check.sample(root, actual)
    return config.model_dump(exclude_none=True), len(columns), len(baseline)


def draft_export(reference: str, actual: str, key: str, connection: Path | None = None) -> None:
    """Draft an exact-text CSV comparison from a reference header and an explicit key."""
    try:
        link = operator(connection)
        config, columns, baseline = csv_recipe(link.project, reference, actual, key)
        write(link.project / "testos.json", config)
        typer.echo(
            json.dumps(
                dict(
                    status="DRAFT",
                    columns=columns,
                    records=baseline,
                    comparison="reference columns as text",
                    execution="NOT_RUN",
                )
            )
        )
    except (*agent_kit.ERRORS, csv.Error) as exc:
        raise typer.BadParameter(
            "Check both CSV files, nonempty cells, unique key and absence of testos.json."
        ) from exc


def profile_folder(link: Connection) -> Path:
    if installed_launcher():
        from .agent_profiles import server_spec
        from .link_check import matches

        spec = server_spec(["agent-link-serve", str(link.root), link.pin])
        if not matches(link.root / CLIENTS["codex"], "codex", spec):
            return link.root / "stable-connector"
    return link.root


def setup(
    project: Path | None = None,
    connection: Path | None = None,
    wizard: bool = False,
    origin: str = "",
    client: str = "",
    quick: bool = False,
) -> None:
    """Use --quick in a project for a reusable local link. With no options, create a demo."""
    if quick:
        if wizard:
            raise typer.BadParameter("Use --quick or --wizard separately")
        project = (project or Path.cwd()).resolve()
        if not connection:
            connection = project_link(project)
    if client and (not (wizard or quick) or client.lower() not in CLIENTS):
        raise typer.BadParameter(
            "Use --quick or --wizard with --client codex, workbuddy or openclaw"
        )
    try:
        root = directory(connection)
        if not root.exists():
            start(root, project)
        link = operator(root)
        if project and project.resolve() != link.project:
            raise ValueError("Different project")
        if origin:
            from .quick_performance import local_path

            local_path(origin)
            if "/" in origin.removeprefix("http://"):
                raise ValueError("Supply a local origin without a path")
            target = root / "target.json"
            entry = dict(connection=link.pin, origin=origin)
            if not target.exists():
                write(target, entry)
            elif read(target) != entry:
                raise ValueError("Create a new link to change origins")
        snippets = profile_folder(link)
        if snippets != root and not snippets.exists():
            snippets.mkdir(mode=0o700)
            profiles(snippets, ["agent-link-serve", str(root), link.pin])
        hints = [
            name for name in CLIENTS if shutil.which(name) or (Path.home() / ("." + name)).is_dir()
        ]
        info = dict(
            project=str(link.project),
            connection=str(root),
            client_hints=hints,
            snippets={
                name: str((snippets / file).relative_to(root)) for name, file in CLIENTS.items()
            },
            state=link.result()["state"],
            discovery=link.inspect_project(),
        )
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check the project. Use --connection with a fresh private path outside it."
        ) from exc
    if quick:
        discovery = info["discovery"]
        typer.echo(
            json.dumps(
                dict(
                    connection=info["connection"],
                    profiles={
                        name: str(root / value)
                        for name, value in info["snippets"].items()
                        if not client or client.lower() == name
                    },
                    pack=discovery["guide"]["pack"],
                    focus=discovery["focus"],
                    review=["review-next", "--connection", str(root)],
                    handoff=["relay", "--connection", str(root)],
                    state=info["state"],
                    choices=discovery["guide"]["choices"],
                    actions=discovery["guide"]["actions"],
                    gaps=discovery["guide"]["questions"],
                    history=discovery["history"]["verified"],
                    execution="NOT_RUN",
                    next_tool={"AVAILABLE": "inspect_test", "COMPLETED": "test_result"}.get(
                        info["state"], "inspect_project"
                    ),
                )
            )
        )
        return
    if not wizard:
        typer.echo(json.dumps(info))
        return
    typer.echo(
        f"本机项目  {link.project}\n配置目录  {root}\n客户端线索  {', '.join(hints) or '无'}"
    )
    name = (
        client.lower()
        or typer.prompt(
            "选择客户端 (codex / workbuddy / openclaw)", default=next(iter(hints), "codex")
        ).lower()
    )
    if name not in CLIENTS:
        raise typer.BadParameter("Choose codex, workbuddy or openclaw")
    from .link_check import diagnose

    result = diagnose(link, snippets, name)
    if result["status"] != "READY":
        reason = {
            "PROFILE_MISMATCH": "配置与当前连接不一致。请保留旧文件，核对项目和安装位置。",
            "PROFILE_CHANGED": "检查时配置发生变化。请核对项目并重新检查。",
            "START_FAILED": "启动超时或失败。请核对安装路径和开始菜单快捷方式。",
            "TOOLS_MISSING": "连接缺少必需工具。请核对 TestOS 版本。",
            "MCP_MISSING": "缺少 MCP 依赖。请使用完整安装包或安装 mcp 依赖。",
        }
        typer.echo("连接自检未通过。" + reason[result["status"]])
        raise typer.Exit(1)
    typer.echo(f"本机连接正常 · {result['tool_count']} 个工具。未执行测试，请在助手中连接。")
    if snippets != root:
        typer.echo("升级后请一次性替换客户端的 testos 条目并重新连接。旧配置已保留。")
    typer.echo(f"请合并至客户端 MCP 配置并保留其他设置。文件为 {snippets / CLIENTS[name]}")
    typer.echo((snippets / CLIENTS[name]).read_text(encoding="utf8"))
    if info["state"] in {"NEEDS_APPROVAL", "EXPIRED"}:
        if not (link.project / "testos.json").is_file():
            typer.echo("尚无默认测试计划，未授权执行。重载助手后发送这句话")
            typer.echo(
                "请用 TestOS 调用 inspect_project 和 propose_test_plan，"
                "列出缺少的条件和需要我确认的测试范围。先不要执行。"
            )
            return
        approve(None, connection, None, True)
    elif info["state"] == "COMPLETED":
        typer.echo(json.dumps(link.result()))
        if not typer.confirm("修正候选结果后，是否预览复测计划", default=False):
            typer.echo("已保留上次结果。可以让助手调用 test_result 查看。")
            return
        recheck(connection, None, True)
    elif info["state"] != "AVAILABLE":
        typer.echo("上一次执行状态需要核实，请先检查本地记录。")
        return
    typer.echo("重载客户端后发送这句话")
    typer.echo("请用 TestOS 核对授权并运行一次。说明差异及修复建议，保留原始预期和证据。")


def publish(
    link: Connection,
    plan: Path | None,
    retry: bool,
    pin: str | None,
    confirm: bool,
    *,
    source: agent_kit.Session | None = None,
) -> Row:
    old = link.active()
    previous = None
    parent = None
    if old and old.status()["state"] in {"AVAILABLE", "CLAIMED_UNKNOWN"}:
        raise ValueError("Another attempt is pending")
    if source is not None and not retry:
        raise ValueError("Regression requires the frozen check")
    if retry:
        base = source or old
        if not base or base.root.parent != link.root or base.result()["state"] != "COMPLETED":
            raise ValueError("No completed run")
        plan = Path(base.ticket["plan"])
        previous = base.folder
        parent = base.result()["receipt"]
    plan = plan.absolute() if plan else link.project / "testos.json"
    if plan.parent != link.project or plan.resolve(strict=True) != plan:
        raise ValueError("Plan outside project")
    ident = fingerprint([link.pin, old.grant if old else None, str(plan), retry])
    if source:
        ident = fingerprint([ident, source.grant])
    # Never overwrite a grant stranded by an interrupted pointer update.
    # A new folder changes the approval digest and needs a fresh preview.
    for _ in range(16):
        folder = link.root / ident
        if not os.path.lexists(folder):
            break
        if (
            folder.resolve(strict=True) != folder
            or not folder.is_dir()
            or os.path.lexists(folder / "claimed.json")
        ):
            raise ValueError("Ambiguous publication")
        ident = fingerprint([ident, "unpublished"])
    else:
        raise ValueError("Too many abandoned publications")
    if pin is None:
        preview = agent_kit.issue(plan, folder, None, previous, parent)
        if not confirm:
            return preview
        typer.echo(
            f"计划  {plan}\n本次仅授权一次，10 分钟内有效。"
            "客户端仅收到项目统计、检查状态、差异位置及凭据摘要。"
        )
        typer.echo(json.dumps(preview, indent=2))
        typer.confirm("确认按以上范围执行一次", default=False, abort=True)
        pin = preview["approval_digest"]
    from .agent_relay import exclusive

    with exclusive(link.root, "publication.lock"):
        if os.path.lexists(link.root / "publishing.lock"):
            raise ValueError("Legacy publication in progress")
        current = link.active()
        if (old.grant if old else None) != (current.grant if current else None):
            raise ValueError("Active run changed")
        report = agent_kit.issue(plan, folder, pin, previous, parent, snippets=False)
        pending = link.root / (uuid4().hex + ".pending")
        write(pending, dict(id=ident, grant=fingerprint(read(folder / "grant.json"))))
        publish_pointer(pending, link.root / "active.json")
        return dict(report, evidence=str(folder))


def approve(
    plan: Path | None = None,
    connection: Path | None = None,
    approve: str | None = None,
    confirm: bool = False,
) -> None:
    """Preview --plan (default testos.json). Use --confirm to review and authorize once."""
    try:
        typer.echo(json.dumps(publish(operator(connection), plan, False, approve, confirm)))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check setup, plan, active grant and approval. Finish any pending check first."
        ) from exc


def recheck(
    connection: Path | None = None, approve: str | None = None, confirm: bool = False
) -> None:
    """Review a separate retest of the last completed check with its criteria pinned."""
    try:
        typer.echo(json.dumps(publish(operator(connection), None, True, approve, confirm)))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check the prior receipt, unchanged criteria and retest approval."
        ) from exc


def link_serve(connection: Path, pin: str, role: str = "", scope: str = "") -> None:
    """Start the stdio server pinned in a generated client profile."""
    try:
        asyncio.run(agent_kit.serve(Connection(directory(connection), pin), role=role, scope=scope))
    except ImportError as exc:
        raise typer.BadParameter("Install testos-cli[mcp]") from exc
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter("Invalid or changed connection") from exc
