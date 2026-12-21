"""One approved, read-only local check across existing tour, HTTP and k6 adapters."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import nullcontext
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from uuid import uuid4

import typer
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from testos_gui.exercises import Exercise
from testos_gui.plugin import BrowserAdapter
from testos_gui.tour import Toggle, Tour
from testos_kernel.ui_map import check_observations

from . import local_api, local_load, ui_tour
from .load_history import read_measurement
from .local_consistency import Consistency, compare
from .local_fixture import WORKING, Fixture
from .local_observer import Invariant, resources
from .project_history import home
from .project_scan import fingerprint
from .ui_report import validate_replay

Record = dict[str, Any]


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(pattern="^/")
    contains: str
    users: int = Field(default=1, ge=1, le=5)
    seconds: int = Field(default=6, ge=4, le=30)
    p95_ms: int | None = None


class Verification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1] = 1
    api: local_api.ApiPlan
    ui: Tour
    load: Probe
    unchanged: Invariant
    observe_pid: int | None = Field(default=None, gt=0)
    consistency: Consistency | None = None

    @model_serializer(mode="wrap")
    def keep_legacy_digest(self, handler: SerializerFunctionWrapHandler) -> Record:
        data: Record = handler(self)
        if self.consistency is None:
            data.pop("consistency", None)
        return data

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if self.ui.origin != self.api.origin or self.ui.engines != ["chromium"]:
            raise ValueError("Use one loopback origin and Chromium")
        if not self.ui.toggles or self.ui.discover or not self.ui.pixels:
            raise ValueError("Provide fixed actions and enable screenshots")
        if self.consistency:
            key = self.consistency.key_column
            if key and (self.unchanged.column in (None, key) or self.unchanged.rows > 10000):
                raise ValueError("Choose separate key and value columns on a small public table")
            for match in self.consistency.matches:
                if match.step > len(self.api.steps) or (
                    match.database == "total" and self.unchanged.total is None
                ):
                    raise ValueError("Check API step and database statistic")
        return self


def browser_pin() -> tuple[Record, str]:
    adapter = BrowserAdapter()
    probe = adapter.probe()
    if not probe.available or not probe.executable or not probe.version:
        raise ValueError("Chromium unavailable")
    with Path(probe.executable).open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(
        driver=adapter.manifest.version,
        playwright=version("playwright"),
        version=probe.version,
        sha256=sha,
        path_hash=fingerprint(probe.executable),
    ), probe.executable


def now() -> str:
    return datetime.now(UTC).isoformat()


def ui_complete(plan: Tour, tour: Record) -> bool:
    """Require the restoration evidence defined by each approved action."""
    if tour["status"] != "OBSERVED" or tour["findings"] or tour["gaps"]:
        return False
    if plan.explore:
        try:
            check_observations(tour)
        except (ValueError, KeyError, TypeError):
            return False
    profiles = {f"chromium-{view}-{theme}" for view in plan.views for theme in plan.themes}
    if {r["profile"] for r in tour["runs"]} != profiles or len(tour["runs"]) != len(profiles):
        return False
    for run in tour["runs"]:
        nodes = {node["page"]: node for node in run["nodes"]}
        if len(nodes) != len(run["nodes"]) or set(nodes) != set(range(len(plan.pages))):
            return False
        for index, node in nodes.items():
            if node["navigation"] != "loaded" or not node.get("sha256") or node["gaps"]:
                return False
            expected_text = {
                (item.tag, item.ordinal, item.kind)
                for item in plan.dynamic_text
                if item.path == plan.pages[index]
            }
            if expected_text:
                found = node["state"].get("dynamic_text", [])
                if (
                    len(found) != len(expected_text)
                    or {(it["tag"], it["ordinal"], it["kind"]) for it in found} != expected_text
                    or any(len(it.get("box", [])) != 4 for it in found)
                ):
                    return False
            actions = [t for t in plan.toggles if t.path == plan.pages[index]]
            if actions:
                state = node["state"]
                checks = state.get("checks", [])
                if (
                    len(checks) != len(actions)
                    or [c["id"] for c in checks] != list(range(len(actions)))
                    or any(not c["executed"] or c["result"] != "PASS" for c in checks)
                ):
                    return False
                for action, check in zip(actions, checks, strict=True):
                    if isinstance(action, Exercise) and state.get("fresh_state") is not True:
                        return False
                    if isinstance(action, Toggle) and (
                        check.get("opened") is not True or check.get("closed") is not True
                    ):
                        return False
    return True


def verify(
    root: Path,
    plan: Verification,
    approved: str,
    *,
    fixture: str = "",
    parent: dict[str, str] | None = None,
) -> Record:
    spec = plan.load
    scenario = local_load.build(
        plan.api.origin + spec.path, spec.contains, "steady", spec.users, spec.seconds, spec.p95_ms
    )
    preview = local_load.run(root, scenario, "steady", "")
    if plan.ui.explore and ui_tour.pin_map(plan.ui)[0] != plan.ui:
        raise ValueError("Use the pinned UI discovery plan")
    engine, _ = browser_pin()
    managed = Fixture(root, fixture) if fixture else None
    if managed and plan.unchanged.file != WORKING:
        raise ValueError("Managed fixture requires working.sqlite")
    database_root = managed.folder if managed else root
    db = plan.unchanged.identity(database_root)
    pid = plan.observe_pid
    born = resources(pid)["created"] if pid else None
    scope: Record = dict(
        format="local-verification/1",
        project=fingerprint(str(root.resolve())),
        plan=plan.model_dump(mode="json"),
        db=db,
        process_created=born,
        browser=engine,
        ui=ui_tour.signature(plan.ui, False),
        api=fingerprint(local_api.binding(root, plan.api)),
        load=preview["digest"],
    )
    warning = "Use disposable public data only. Screenshots saved. No database reset."
    if managed:
        scope.update(format="local-verification/2", fixture=managed.binding)
        warning = (
            f"Use public data only. Screenshots saved. Restore only {managed.work} after testing."
        )
    checks = plan.consistency
    key = checks.key_column if checks else None
    if checks:
        scope["format"] = "local-verification/3"
        if key:
            scope["keyed_sha"] = plan.unchanged.observe(database_root, db, key=key)["keyed_sha"]
    digest = fingerprint(scope)
    if not approved:
        return dict(
            status="PREVIEW",
            digest=digest,
            scope=scope,
            load_preview=preview,
            order=["initial", "ui", "api", "load", "final"],
            warning=warning,
            next="Review all data, actions and load. Repeat with --approve <digest>.",
        )
    if digest != approved:
        raise ValueError("Review the changed scope")

    rid = uuid4().hex
    folder = home(root) / "verification" / rid
    folder.mkdir(parents=True)
    record: Record = dict(
        id=rid,
        plan=digest,
        started=now(),
        release="UNDECIDED",
        gate="INCONCLUSIVE",
        observations=[],
        steps={k: "NOT_RUN" for k in ("ui", "api", "load")},
        gaps=[],
    )
    if parent:
        record["original"] = parent
    (folder / "plan.json").write_text(json.dumps(scope, indent=2), encoding="utf8")
    steps = record["steps"]

    def observe(label: str) -> bool:
        sample: Record = {"stage": label}
        record["observations"].append(sample)
        result = plan.unchanged.observe(database_root, db, key=key)
        if key and result["keyed_sha"] != scope["keyed_sha"]:
            result["matched"] = False
            if "keyed_data_changed" not in record["gaps"]:
                record["gaps"].append("keyed_data_changed")
        sample["database"] = result
        if pid:
            try:
                sample["process"] = resources(pid, born)
            except ValueError:
                record["gaps"].append("process_unavailable")
        if not result["matched"]:
            if label == "initial":
                record["gaps"].append("unexpected_starting_data")
            else:
                record["gate"] = "BLOCK"
                # Preserve both snapshots, but count the same recovery action only once.
                if "restore_fixture_before_retest" not in record["gaps"]:
                    record["gaps"].append("restore_fixture_before_retest")
            return False
        return not pid or "process" in sample

    def exercise() -> None:
        active, exe = browser_pin()
        if active != engine:
            raise ValueError("Browser changed")
        steps["ui"] = "INCONCLUSIVE"
        evidence, tour, sha = ui_tour.execute(plan.ui, folder, "", chromium_path=exe)
        record["ui"] = dict(id=tour["run_id"], sha=sha, coverage=tour["coverage"])
        validate_replay(evidence, sha, scope["ui"])
        coverage = tour["coverage"]
        complete = ui_complete(plan.ui, tour)
        steps["ui"] = "OBSERVED" if complete else "REVIEW" if tour["findings"] else "INCONCLUSIVE"
        if not complete:
            record["gaps"].append("check_ui_observations")
        if coverage["failed"]:
            record["gate"] = "BLOCK"
        if not observe("after_ui") or not complete:
            return

        steps["api"] = "INCONCLUSIVE"
        matches = checks.matches if checks else []
        values: list[int | None] = [None] * len(matches)

        def collect(index: int, obj: Record) -> None:
            for i, rule in enumerate(matches):
                if rule.step == index:
                    values[i] = rule.extract(obj)

        result = (
            local_api.check(plan.api, observe=collect) if matches else local_api.check(plan.api)
        )
        record["api"] = result
        steps["api"] = result["gate"]
        if result["gate"] == "BLOCK":
            record["gate"] = "BLOCK"
        healthy = observe("after_api")
        if matches:
            outcomes = compare(matches, values, record["observations"][-1]["database"])
            record["consistency"] = dict(values=values, results=outcomes)
            if "BLOCK" in outcomes:
                record["gate"] = "BLOCK"
                record["gaps"].append("api_database_mismatch")
            if "INCONCLUSIVE" in outcomes:
                record["gaps"].append("missing_consistency_observation")
            if any(s != "PASS" for s in outcomes):
                return
        if not healthy or result["gate"] != "PASS":
            return

        steps["load"] = "INCONCLUSIVE"
        measurement = local_load.run(root, scenario, "steady", scope["load"])
        record["load"] = {
            k: measurement[k] for k in ("id", "sha", "gate", "response", "performance")
        }
        steps["load"] = measurement["gate"]
        if measurement["gate"] == "INCONCLUSIVE":
            record["gaps"].append("check_load_measurement_or_target")
        if measurement["gate"] == "BLOCK":
            record["gate"] = "BLOCK"

    def run_checked() -> None:
        started = False
        claimed = False
        try:
            if managed:
                record["recovery"] = "NOT_STARTED"
                managed.begin(rid)
                claimed = True
            started = observe("initial")
            if started:
                exercise()
        except (KeyboardInterrupt, Exception) as exc:
            record["gaps"].append(type(exc).__name__)
            if managed and not claimed:
                record["gaps"].append("check_fixture_or_reset")
        finally:
            if started:
                try:
                    if (
                        observe("final")
                        and not record["gaps"]
                        and steps == dict(ui="OBSERVED", api="PASS", load="PASS")
                    ):
                        record["gate"] = "PASS"
                except (KeyboardInterrupt, Exception) as exc:
                    record["gaps"].append("final_observation_failed_" + type(exc).__name__)
            if managed and claimed:
                try:
                    record["recovery"] = managed.restore()
                except (KeyboardInterrupt, Exception) as exc:
                    record["recovery"] = "FAILED"
                    record["gaps"].append("recovery_failed_" + type(exc).__name__)
                    if record["gate"] != "BLOCK":
                        record["gate"] = "INCONCLUSIVE"

    try:
        with managed.exclusive() if managed else nullcontext():
            run_checked()
    except (KeyboardInterrupt, OSError, ValueError, sqlite3.Error) as exc:
        record["gaps"].append("fixture_unavailable_" + type(exc).__name__)
        if record["gate"] != "BLOCK":
            record["gate"] = "INCONCLUSIVE"
    finally:
        record["finished"] = now()
        with (folder / "report.json").open("x", encoding="utf8") as stream:
            json.dump(record, stream, indent=2, allow_nan=False)
    return dict(record, sha=fingerprint(record), folder=str(folder))


def verify_local(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option(""),
    fixture: str = typer.Option("", help="Only use and restore this TestOS-created copy."),
) -> None:
    """Verify a disposable loopback app with Chromium, JSON GETs, k6 and a SQLite invariant."""
    try:
        if file.stat().st_size > 2**20:
            raise ValueError("Too large")
        plan = Verification.model_validate(local_api.decode(file.read_bytes()))
        result = verify(project, plan, approve, fixture=fixture)
    except (
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
        ImportError,
        RuntimeError,
        OSError,
    ) as exc:
        typer.echo(
            "INCONCLUSIVE: check scope, database, process, browser, k6 and plan digest", err=True
        )
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, indent=2, allow_nan=False))
    if approve:
        raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))


def _read_one(root: Path, rid: str, sha: str) -> Record:
    """Check one pinned record and its linked browser and load artifacts."""
    if not re.fullmatch("[a-f0-9]{32}", rid) or not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Invalid run or digest")
    folder = home(root) / "verification" / rid

    def read(name: str) -> Record:
        path = folder / name
        if path.resolve(strict=True) != path or path.stat().st_size > 2**20:
            raise ValueError("Invalid evidence")
        return local_api.decode(path.read_bytes())

    report = read("report.json")
    scope = read("plan.json")
    if (
        fingerprint(report) != sha
        or report["id"] != rid
        or report["plan"] != fingerprint(scope)
        or scope["format"]
        != (
            "local-verification/3"
            if "consistency" in scope["plan"]
            else "local-verification/2"
            if "fixture" in scope
            else "local-verification/1"
        )
        or scope["project"] != fingerprint(str(root.resolve()))
        or report["release"] != "UNDECIDED"
    ):
        raise ValueError("Invalid verification")
    steps = report["steps"]
    if (
        set(steps) != {"api", "ui", "load"}
        or not set(steps.values())
        <= {"NOT_RUN", "INCONCLUSIVE", "PASS", "BLOCK", "OBSERVED", "REVIEW"}
        or report["gate"] not in ("PASS", "BLOCK", "INCONCLUSIVE")
    ):
        raise ValueError("Invalid statuses")
    checked_ui = False
    if "ui" in report:
        ui = report["ui"]
        if not re.fullmatch("tour-[a-f0-9]{32}", ui["id"]):
            raise ValueError("Invalid tour")
        location = folder / ui["id"]
        if (location / "tour.json").resolve(strict=True) != location / "tour.json":
            raise ValueError("Invalid tour location")
        tour = validate_replay(location, ui["sha"], scope["ui"])
        if tour["run_id"] != ui["id"] or tour["coverage"] != ui["coverage"]:
            raise ValueError("Invalid tour evidence")
        checked_ui = ui_complete(Tour.model_validate(scope["plan"]["ui"]), tour)
    if "load" in report:
        load = report["load"]
        result = read_measurement(root, load["id"], load["sha"])
        if result["plan"] != scope["load"] or result["gate"] != steps["load"]:
            raise ValueError("Invalid load evidence")
    samples = report["observations"]
    rule = scope["plan"]["unchanged"]
    api_steps = report.get("api", {}).get("steps", [])
    changed = any(
        x["stage"] != "initial" and x.get("database", {}).get("matched") is False for x in samples
    )
    cross: list[str] = []
    if scope["format"] == "local-verification/3":
        binding = Verification.model_validate(scope["plan"]).consistency
        if binding is None:
            raise ValueError("Missing consistency plan")
        if binding.key_column:
            reference = scope["keyed_sha"]
            if not re.fullmatch("[0-9a-f]{64}", reference):
                raise ValueError("Invalid row binding")
            for sample in samples:
                db = sample.get("database")
                if db and db["matched"] and db.get("keyed_sha") != reference:
                    raise ValueError("Invalid keyed observation")
        if binding.matches and ("consistency" in report or report["gate"] == "PASS"):
            evidence = report.get("consistency")
            if not isinstance(evidence, dict):
                raise ValueError("Missing reconciliation evidence")
            after = [x["database"] for x in samples if x["stage"] == "after_api"]
            if len(after) != 1 or not isinstance(evidence["values"], list):
                raise ValueError("Missing API or database observation")
            cross = compare(binding.matches, evidence["values"], after[0])
            if cross != evidence["results"] or (
                report["gate"] == "PASS" and any(status != "PASS" for status in cross)
            ):
                raise ValueError("Invalid reconciliation")
    if report["gate"] == "BLOCK" and not (
        changed
        or "BLOCK" in cross
        or report.get("ui", {}).get("coverage", {}).get("failed")
        or (steps["api"] == "BLOCK" and report.get("api", {}).get("gate") == "BLOCK")
        or (steps["load"] == "BLOCK" and "load" in report)
    ):
        raise ValueError("Missing failure evidence")
    if report["gate"] == "PASS" and (
        report["gaps"]
        or ("fixture" in scope and report.get("recovery") not in ("RESTORED", "UNCHANGED"))
        or steps != dict(ui="OBSERVED", api="PASS", load="PASS")
        or not all(k in report for k in steps)
        or report["api"]["gate"] != "PASS"
        or len(api_steps) != len(scope["plan"]["api"]["steps"])
        or any(x["status"] != "PASS" for x in api_steps)
        or not checked_ui
        or [x["stage"] for x in samples] != ["initial", "after_ui", "after_api", "final"]
        or any(
            x["database"]["matched"] is not True
            or x["database"]["rows"] != rule["rows"]
            or x["database"]["total"] != rule["total"]
            for x in samples
        )
        or scope["plan"]["observe_pid"]
        and any("process" not in x for x in samples)
    ):
        raise ValueError("Missing supporting evidence")
    recovery = report.get("recovery", "NOT_STARTED" if "fixture" in scope else "UNMANAGED")
    if recovery not in {"RESTORED", "UNCHANGED", "FAILED", "NOT_STARTED", "UNMANAGED"}:
        raise ValueError("Invalid recovery state")
    row: Record = dict(
        id=rid,
        recovery=recovery,
        plan=fingerprint(scope),
        gate=report["gate"],
        steps=steps,
        data_changed=changed
        if changed or (len(samples) > 1 and samples[-1].get("database", {}).get("matched") is True)
        else None,
        observations=len(samples),
        gaps=len(report["gaps"]),
        release="UNDECIDED",
    )
    if cross:
        row["consistency"] = cross
    if "original" in report:
        row.update(original=report["original"]["id"], original_sha=report["original"]["sha"])
    return row


def summary(root: Path, rid: str, sha: str) -> Record:
    """A repeat is only verifiable while each linked original failure remains intact."""
    result = current = _read_one(root, rid, sha)
    seen = {rid}
    while "original" in current:
        parent = current["original"]
        if parent in seen:
            raise ValueError("Invalid retest chain")
        seen.add(parent)
        current = _read_one(root, parent, current["original_sha"])
        if current["gate"] != "BLOCK" or current["plan"] != result["plan"]:
            raise ValueError("Invalid original failure or retest scope")
    return result


def verification_result(
    run_id: str,
    sha: str = typer.Option(...),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
) -> None:
    """Reopen one pinned verification and check the linked tour and load records."""
    try:
        result = summary(project, run_id, sha)
    except (KeyError, TypeError, ValueError, RecursionError, OSError) as exc:
        typer.echo("INCONCLUSIVE: invalid or missing evidence", err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result))
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))
