"""Adapt existing local drivers to a single operator-approved agent kit."""

import os
import re
import sys
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field
from testos_gui.tour import Tour

from . import (
    api_flow,
    async_observation,
    brokers,
    example_plan,
    flow_observer,
    local_api,
    local_load,
    local_series,
    local_verification,
    managed_sequence,
    monitors,
    professional,
    project_scope,
    response_records,
    rule_check,
    ui_report,
    ui_tour,
)
from . import (
    journey as journeys,
)
from .agent_kit import PlanFormat
from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]


class Load(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: str
    marker: str
    profile: Literal["steady", "step", "stress", "spike", "soak"]
    users: int
    seconds: int
    p95_ms: int | None = None
    segments: int = Field(default=1, ge=1, le=4)

    def measure(self, root: Path, pin: str) -> Row:
        scenario = local_load.build(
            self.url, self.marker, self.profile, self.users, self.seconds, self.p95_ms
        )
        if self.segments == 1:
            return local_load.run(root, scenario, self.profile, pin)
        if self.profile != "soak":
            raise ValueError("Only soak supports segments")
        return local_series.collect(root, scenario, self.segments, pin)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    format: PlanFormat
    monitor: monitors.Mode | None = None
    contract: rule_check.Rule | None = None
    examples: example_plan.Examples | None = None
    broker: brokers.Mode | None = None
    focus: project_scope.Focus | None = None
    observation: async_observation.Mode | None = None
    project: bool = False
    flow: api_flow.Flow | None = None
    sequence: managed_sequence.Sequence | None = None
    journey: journeys.Basis | None = None
    api: local_api.ApiPlan | None = None
    records: list[response_records.ResponseRecords] = Field(default_factory=list, max_length=8)
    ui: Tour | None = None
    load: Load | None = None
    form: str | None = Field(default=None, pattern=r"^form:[0-9a-f]{64}$")
    verification: local_verification.Verification | None = None
    fixture: str = ""

    def order(self) -> list[str]:
        stages: list[str] = []
        origins = set()
        if self.format == "agent-plan/1" and (self.flow or self.ui and self.ui.discover):
            raise ValueError("Legacy approvals exclude managed API writes and discovery")
        if self.contract:
            stages.append("contract")
        if self.monitor:
            stages.append(self.monitor)
        if self.examples:
            stages.append("examples")
        if self.broker:
            stages.append(self.broker)
        if self.observation:
            stages.append(self.observation)
        if self.sequence:
            stages.append("flow")
        if self.flow:
            stages.append("flow")
        if self.project:
            stages.append("project")
        if self.api:
            stages.append("api")
            origins.add(self.api.origin)
        if self.ui:
            ui = self.ui
            if (
                ui.engines != ["chromium"]
                or (
                    ui.discover
                    and (ui.toggles or len(ui.themes) * len(ui.views) != 1 or ui.max_pages > 8)
                )
                or ui.explore
                or ui.session
                or not ui.pixels
                or len(ui.pages) > 8
            ):
                raise ValueError("Use bounded public Chromium pages with screenshots")
            stages.append("ui")
            origins.add(ui.origin)
        if self.load:
            uri = urlsplit(self.load.url)
            origins.add(f"{uri.scheme}://{uri.netloc}")
            stages.append("series" if self.load.segments > 1 else "load")
        if self.form:
            stages.append("form")
        if self.verification:
            stages.append("verification")
        if (
            not stages
            or (self.format == "agent-plan/9") != bool(self.contract)
            or (self.contract and (stages != ["contract"] or self.records))
            or (self.format == "agent-plan/8") != bool(self.monitor)
            or (self.monitor and (stages != [self.monitor] or self.records))
            or (self.format == "agent-plan/7") != bool(self.examples)
            or (self.examples and (stages != ["examples"] or self.records))
            or (self.format == "agent-plan/6") != bool(self.broker)
            or (self.broker and (stages != [self.broker] or self.records))
            or (self.format == "agent-plan/5") != bool(self.focus)
            or (self.focus and (stages != ["project"] or self.records))
            or (self.format == "agent-plan/4") != bool(self.observation)
            or (self.observation and (stages != [self.observation] or self.records))
            or (self.format in ("agent-plan/3", "agent-plan/10")) != bool(self.sequence)
            or (self.format == "agent-plan/10") != bool(self.journey)
            or (self.sequence and (stages != ["flow"] or self.records))
            or (
                self.format == "agent-plan/2" and (stages not in (["flow"], ["ui"]) or self.records)
            )
            or len(origins) > 1
            or (self.fixture and not self.verification)
            or ((self.form or self.verification or self.flow) and len(stages) != 1)
        ):
            raise ValueError("Use one origin or one isolated lifecycle")
        return stages


def prepare(root: Path, plan: Plan, parent: str | None) -> tuple[Row, Row]:
    order = plan.order()
    bundled = Path(sys.executable).parent.parent / "modules" / "browsers"
    if bundled.is_dir() and Path(sys.executable).parent.name == "runtime":
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(bundled))
    pins: Row = {}
    runtime: Row = {}
    subject: Row = {}
    if plan.contract:
        pins["contract"], subject["contract"], runtime["contract"] = rule_check.bind(
            root, plan.contract
        )
    if plan.monitor:
        pins[plan.monitor] = monitors.bind(root, plan.monitor)
    if plan.examples:
        pins["examples"], subject["examples"], runtime["examples"] = example_plan.bind(
            root, plan.examples
        )
    if plan.broker:
        pins[plan.broker] = brokers.bind(root, plan.broker)
    if plan.observation:
        pins[plan.observation] = async_observation.bind(root, plan.observation)
    if plan.sequence:
        if plan.journey:
            pins["journey"] = journeys.bind(root, plan.journey, plan.sequence)
            if plan.journey.sources:
                from .project_scan import scan

                inventory: dict[str, bytes] = {}
                scan(root, inventory=inventory)
                subject["journey"] = journeys.implementation(inventory, plan.journey)
        pins["flow"] = managed_sequence.bind(
            root, plan.sequence, pins.get("journey", {}).get("correlation")
        )
    if plan.flow:
        pins["flow"] = api_flow.bind(root, plan.flow)
    if plan.project:
        from . import project_center, project_suite

        if plan.focus:
            files: dict[str, bytes] = {}
            scoped = project_scope.build(root, plan.focus, files)
            project_suite.persist(root, scoped)
            key = fingerprint(scoped)
            subject["file_hashes"] = project_scope.hashes(files)
        else:
            key = project_center.bind_suite(root)
        suite = project_suite.checked_suite(root, key)
        if len(suite["cases"]) > 64:
            raise ValueError("Narrow this project suite")
        subject.update(suite=key, snapshot=suite.pop("snapshot"))
        pins["project"] = dict(
            suite=suite,
            notice="Runs trusted project code twice in temporary copies. Use disposable data.",
        )
    if plan.api:
        pins["api"] = fingerprint(local_api.binding(root, plan.api))
    if plan.records:
        pins["records"] = response_records.binding(plan.api, plan.records)
    if plan.ui:
        driver, runtime["browser"] = local_verification.browser_pin()
        pins["ui"] = dict(driver=driver, signature=ui_tour.signature(plan.ui, False))
    if plan.load:
        preview = plan.load.measure(root, "")
        pins[order[-1]] = dict(
            digest=preview["digest"], engine=preview["engine"], stages=preview["stages"]
        )
    if plan.form:
        from . import form_workflow

        review = form_workflow.measure(root, dict(action="verify_preview", ref=plan.form))
        runtime["form"] = review.pop("digest")
        pins["form"] = review
    if plan.verification:
        preview = local_verification.verify(root, plan.verification, "", fixture=plan.fixture)
        pins["verification"] = dict(digest=preview["digest"], scope=preview["scope"])
    record = dict(
        format=plan.format,
        project=str(root),
        spec=plan.model_dump(
            mode="json",
            exclude={
                k
                for k in (
                    "flow",
                    "sequence",
                    "journey",
                    "observation",
                    "focus",
                    "broker",
                    "examples",
                    "monitor",
                    "contract",
                )
                if getattr(plan, k) is None
            },
        ),
        order=order,
        pins=pins,
        subject=subject,
        parent=parent,
    )
    return record, runtime


def execute(root: Path, folder: Path, kind: str, plan: Plan, record: Row, runtime: Row) -> Row:
    pin = record["pins"][kind]
    if plan.contract and kind == "contract":
        result = rule_check.run(root, plan.contract, pin, runtime["contract"])
        write(folder / "contract.json", result)
        return dict(sha=fingerprint(result))
    if plan.monitor and kind == plan.monitor:
        sample = monitors.run(root, plan.monitor, pin)
        write(folder / (kind + ".json"), sample)
        return dict(sha=fingerprint(sample))
    if plan.examples and kind == "examples":
        batch = example_plan.run(runtime["examples"])
        write(folder / "examples.json", batch)
        return dict(sha=fingerprint(batch))
    if plan.broker and kind == plan.broker:
        counters = brokers.run(root, plan.broker, pin)
        write(folder / (kind + ".json"), counters)
        return dict(sha=fingerprint(counters))
    if plan.observation and kind == plan.observation:
        observed_batch = async_observation.run(root, plan.observation, pin)
        write(folder / (kind + ".json"), observed_batch)
        return dict(sha=fingerprint(observed_batch))
    if kind == "flow":
        if plan.sequence:
            checkpoints = {}
            if plan.journey:
                if journeys.bind(root, plan.journey, plan.sequence) != record["pins"]["journey"]:
                    raise ValueError("Changed journey")
                checkpoints = {
                    i: (s.observe, record["pins"]["journey"]["observations"][s.observe])
                    for i, s in enumerate(plan.journey.steps, 1)
                    if s.observe
                }
            flow_report = managed_sequence.run(
                root,
                plan.sequence,
                pin,
                checkpoints=checkpoints,
                linked=record["pins"].get("journey", {}).get("correlation"),
            )
        elif plan.flow:
            flow_report = api_flow.run(root, plan.flow, pin)
        else:
            raise ValueError("Missing flow")
        write(folder / "flow.json", flow_report)
        return dict(sha=fingerprint(flow_report))
    if kind == "project":
        from .project_suite import execute as run_suite

        report, path = run_suite(root, record["subject"]["suite"])
        return dict(id=path.name, sha=fingerprint(report))
    if kind == "api" and plan.api:
        observed = response_records.check(plan.api, plan.records, folder)
        write(folder / "api.json", observed)
        return dict(sha=fingerprint(observed))
    if kind == "ui" and plan.ui:
        if local_verification.browser_pin() != (pin["driver"], runtime["browser"]):
            raise ValueError("Browser changed after approval")
        path, _, sha = ui_tour.execute(plan.ui, folder, "", chromium_path=runtime["browser"])
        return dict(id=path.name, sha=sha)
    if kind in ("load", "series") and plan.load:
        report = plan.load.measure(root, pin["digest"])
        if kind == "series":
            return dict(id=report["series"], sha=fingerprint(report))
    elif kind == "form" and plan.form:
        from . import form_workflow

        report = form_workflow.measure(
            root, dict(action="verify_run", ref=plan.form, approved=runtime["form"])
        )
        return dict(id=report["result"]["id"], sha=report["sha"])
    elif kind == "verification" and plan.verification:
        report = local_verification.verify(
            root, plan.verification, pin["digest"], fixture=plan.fixture
        )
    else:
        raise ValueError("No such driver")
    return dict(id=report["id"], sha=report["sha"])


def observed(root: Path, folder: Path, kind: str, plan: Plan, record: Row, ref: Row) -> Row:
    pin = record["pins"][kind]
    sha = ref["sha"]
    if kind in {
        "flow",
        "api",
        "queue",
        "eventual",
        "rabbitmq",
        "kafka",
        "examples",
        "contract",
        *monitors.DEPENDENCIES,
    }:
        data = read(folder / (kind + ".json"))
        if fingerprint(data) != sha:
            raise ValueError("Stage observations changed")
        return data
    rid = ref["id"]
    if kind == "project":
        from .project_center import read as read_suite
        from .project_history import home
        from .project_suite import checked_suite

        key = record["subject"]["suite"]
        if not re.fullmatch(r"run-[0-9a-f]{32}\.json", rid):
            raise ValueError("Invalid run")
        checked_suite(root, key)
        data = read_suite(home(root) / "suites" / key / rid)
        if fingerprint(data) != sha or data["plan"] != key or data["report"] != rid:
            raise ValueError("Suite evidence changed")
        return data
    if kind == "ui" and plan.ui:
        if not re.fullmatch(r"tour-[0-9a-f]{32}", rid):
            raise ValueError("Invalid tour")
        data = ui_report.validate_replay(folder / rid, sha, pin["signature"])
        extra: Row = {}
        if plan.ui.discover:
            from .ui_map import reversible

            nodes = [n for run in data["runs"] for n in run["nodes"]]
            extra.update(
                pages_observed=sum(n["navigation"] == "loaded" for n in nodes),
                candidate_pages=len(
                    {p for n in nodes for p in n["state"].get("suggested_pages", [])}
                    - set(plan.ui.pages)
                ),
                reversible_candidates=sum(
                    len(reversible(n["state"], plan.ui.pages[n["page"]])) for n in nodes
                ),
            )
        return dict(
            **extra,
            gate="PASS" if local_verification.ui_complete(plan.ui, data) else "INCONCLUSIVE",
            findings=len(data["findings"]),
            gaps=len(data["gaps"]),
            profiles=len(data["runs"]),
        )
    data = professional.evidence(root, kind, rid, sha)
    expected = (
        rid
        + "."
        + fingerprint(dict(id=rid, scope=pin["scope"], revision=pin["adapter_sha"], original=None))
        if kind == "form"
        else pin["digest"]
    )
    if data["plan"] != expected:
        raise ValueError("Different approved scope")
    return data


def summarize(kind: str, data: Row, plan: Plan) -> Row:
    out: Row = dict(kind=kind, gate=data["gate"])
    if kind == "contract":
        out.update(rule_check.summary(data))
    elif kind == "examples":
        out.update(example_plan.summary(data))
    elif kind in ("rabbitmq", "kafka", *monitors.DEPENDENCIES):
        out.update({k: data[k] for k in ("reason", "observations", "failed_limits")})
    elif kind in ("eventual", "queue"):
        out.update(
            {k: data[k] for k in ("reason", "observations", "samples", "elapsed_ms") if k in data}
        )
    elif kind == "flow":
        out.update(steps=data["steps"], recovery=data["recovery"])
    elif kind == "api":
        if not plan.api:
            raise ValueError("API not approved")
        out["steps"] = []
        for s, step in zip(data["steps"], plan.api.steps, strict=True):
            rules = {
                "type": sorted(step.fields),
                "minimum": sorted(step.bounds),
                "maximum": sorted(step.bounds),
                "value": sorted(step.expect),
                "previous": step.same,
            }
            failures = []
            for failure in s.get("failures", []):
                check, _, key = failure.partition(":")
                failures.append(dict(check=check, position=rules[check].index(key) + 1))
            out["steps"].append(
                dict(
                    step=s["step"],
                    status=s["status"],
                    http_status=s.get("http_status"),
                    expected_status=step.status,
                    reason=s.get("reason"),
                    failures=failures,
                )
            )
            if "records" in s:
                out["steps"][-1]["records"] = s["records"]
    elif kind == "project":
        out.update(
            counts=data["counts"],
            changed=data["changed"],
            gaps=len(data["gaps"]),
            failed_cases=[i for i, c in enumerate(data["cases"], 1) if c["status"] == "BLOCK"],
        )
    else:
        for key in (
            "requests",
            "performance",
            "response",
            "p95_ms",
            "failure_rate",
            "rps",
            "validity",
            "complete",
            "measured_seconds",
            "gaps",
            "findings",
            "profiles",
            "pages_observed",
            "candidate_pages",
            "reversible_candidates",
            "recovery",
            "observations",
            "data_changed",
        ):
            if key in data:
                out[key] = data[key]
        if kind == "form":
            out["discrepancies"] = len(data["discrepancies"])
            out["steps"] = [
                {k: s[k] for k in ("business", "api", "database", "page") if k in s}
                for s in data["lifecycle"]
            ]
        if kind == "series":
            out["segments"] = [
                {k: s[k] for k in ("gate", "validity", "response", "performance")}
                for s in data["segments"]
            ]
        if kind in ("series", "load") and plan.load:
            out["p95_target_ms"] = plan.load.p95_ms
    return out


def collect(folder: Path, record: Row, plan: Plan, refs: Row, runtime: Row | None) -> Row:
    gate = "PASS"
    stages = []
    root = Path(record["project"])
    for kind in plan.order():
        if gate != "PASS":
            stages.append(dict(kind=kind, gate="NOT_RUN"))
            continue
        if runtime is not None:
            refs[kind] = execute(root, folder, kind, plan, record, runtime)
        data = observed(root, folder, kind, plan, record, refs[kind])
        summary = summarize(kind, data, plan)
        if plan.focus:
            from .repair_context import positions

            summary["failures"] = positions(data, record["pins"]["project"]["suite"])
            summary["scope"] = plan.focus.mode
            summary["tests_selected"] = len(plan.focus.tests)
            summary["tests_total"] = len(record["pins"]["project"]["suite"]["test_hashes"])
        stages.append(summary)
        gate = data["gate"]
        if gate not in ("PASS", "BLOCK", "INCONCLUSIVE"):
            raise ValueError("Invalid outcome")
    facts: Row = dict(stages=stages)
    if plan.journey and record["pins"]["journey"].get("proof"):
        from .journey_history import criteria

        linked = record["pins"]["journey"].get("correlation", {})
        tracked = record["subject"].get("journey")
        facts["journey"] = dict(
            format=record["pins"]["journey"]["proof"],
            rules=criteria(record),
            parent=record["parent"],
            revision=fingerprint(tracked) if tracked else None,
            steps=len(plan.journey.steps),
            linked=linked.get("step"),
            cache="eventual" in linked.get("profiles", {}),
            monitors={str(i): s.observe for i, s in enumerate(plan.journey.steps, 1) if s.observe},
            managed="fixture" in record["pins"]["flow"],
        )
        parallel = {
            str(i): [s.workers, s.conflicts]
            for i, s in enumerate(plan.journey.steps, 1)
            if s.workers > 1
        }
        if parallel:
            facts["journey"]["parallel"] = parallel
        if linked.get("stable_ms"):
            facts["journey"]["stable_ms"] = linked["stable_ms"]
    return dict(
        approval=fingerprint(record),
        gate=gate,
        release="UNDECIDED",
        facts=facts,
        sources=refs,
    )


def project_result(folder: Path, pin: str, record: Row) -> Row:
    """Reopen the exact suite behind a verified receipt without relying on case order."""
    report = read(folder / "receipt.json")
    if fingerprint(report) != pin or report["approval"] != fingerprint(record):
        raise ValueError("Changed project receipt")
    return observed(
        Path(record["project"]),
        folder,
        "project",
        Plan.model_validate(record["spec"]),
        record,
        report["sources"]["project"],
    )


def verified(folder: Path, pin: str) -> Row:
    record = read(folder / "approval.json")
    report = read(folder / "receipt.json")
    if fingerprint(report) != pin or report["approval"] != fingerprint(record):
        raise ValueError("Changed receipt")
    plan = Plan.model_validate(record["spec"])
    if fingerprint(collect(folder, record, plan, report["sources"], None)) != pin:
        raise ValueError("Changed driver evidence")
    return record


def perform(
    plan: Path, folder: Path, approve: str | None, previous: Path | None, previous_sha: str | None
) -> Row:
    if bool(previous) != bool(previous_sha) or plan.resolve(strict=True) != plan:
        raise ValueError("Missing original evidence or unsafe plan path")
    spec = Plan.model_validate(read(plan))
    record, runtime = prepare(plan.parent, spec, previous_sha)
    if previous and previous_sha:
        prior = verified(previous, previous_sha)
        if any(
            fingerprint(prior[k]) != fingerprint(record[k])
            for k in ("format", "project", "spec", "order", "pins")
        ):
            raise ValueError("Retest requires unchanged criteria, tests and engines")
        for stage in read(previous / "receipt.json")["facts"]["stages"]:
            if stage.get("recovery") not in (None, "RESTORED", "UNCHANGED", "UNMANAGED"):
                if not (
                    spec.sequence
                    and (spec.sequence.observer or "guard" in record["pins"]["flow"])
                    and flow_observer.confirmed(
                        plan.parent, record["pins"]["flow"], read(previous / "flow.json")["run"]
                    )
                ):
                    raise ValueError("Resolve recovery first")
    digest = fingerprint(record)
    if approve is None:
        return dict(status="PREVIEW", digest=digest, **record)
    if approve != digest:
        raise ValueError("Approved test changed")
    folder.mkdir(mode=0o700)
    write(folder / "approval.json", record)
    if fingerprint(read(folder / "approval.json")) != digest:
        raise ValueError("Binding unavailable")
    report = collect(folder, record, spec, {}, runtime)
    write(folder / "receipt.json", report)
    return dict(report, digest=fingerprint(report))
