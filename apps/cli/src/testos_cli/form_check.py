"""Approved local form actions on a single managed copy with verified cleanup."""

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import typer
from testos_contracts.form import (
    MAX_RECORDS,
    FormPlan,
    FormSequence,
    RecordExpectations,
    parse_form,
)
from testos_gui.form import CAPTURE_MS, CLIENT_URL, FormBrowser, read_pairs
from testos_kernel.form import evaluate, expected_rows

from .local_api import decode
from .local_consistency import Match
from .local_fixture import WORKING, Fixture, contents, regular
from .local_observer import Invariant
from .local_verification import browser_pin
from .project_history import home
from .project_scan import fingerprint

Row = dict[str, Any]
FAILURES = (ValueError, KeyError, TypeError, OSError, sqlite3.Error, ImportError, RuntimeError)
NOTE = (
    "One POST with synthetic values. Runs the reviewed Python adapter up to five "
    "times as your OS user. Use only a disposable application with no external effects. "
    "TestOS restores only its SQLite copy. Inspect adapter, role and rule before approving."
)


def digest(path: Path) -> str:
    regular(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def client_bundle(root: Path, file: Path) -> bytes:
    file = file.absolute()
    if file.parent != root or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}\.js", file.name):
        raise ValueError("Select a reviewed project-root JavaScript bundle")
    regular(file)
    if not 0 < file.stat().st_size <= 2_097_152:
        raise ValueError("Use a non-empty bundle up to 2 MiB")
    return file.read_bytes()


def json_matches(plan: FormPlan, data: bytes) -> bool:
    # Avoid bool/int equality, double keys, implicit coercion and binary payloads.
    if not data.isascii():
        raise ValueError("Only synthetic ASCII values are supported")
    observed = decode(data)
    fields = plan.synthetic()
    if fields.keys() != observed.keys():
        return False
    for name, value in plan.fields.items():
        expected = value if type(value) is int else fields[name]
        if type(observed[name]) is not type(expected) or observed[name] != expected:
            return False
    return True


def save(path: Path, record: Row) -> None:
    with path.open("x", encoding="utf8") as stream:
        # Six reviewed changes contain repeated step and projection evidence.
        detailed = record.get("scope", {}).get("plan", {}).get("version") == 4
        json.dump(record, stream, indent=None if detailed else 2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def metrics(observed: Row) -> Row:
    return {k: observed[k] for k in ("rows", "total", "keyed_sha")}


def oracle(plan: FormPlan, fixture: Fixture) -> tuple[Row, Row, Invariant, Row]:
    pairs: list[tuple[int, int]] = []
    probe = Invariant(file=WORKING, table=plan.table, rows=0, column=plan.column, total=0)
    pin = probe.identity(fixture.folder)
    initial = probe.observe(fixture.folder, pin, key=plan.key, collect_pairs=pairs.extend)
    expected = expected_rows(plan, pairs)
    final = dict(
        rows=len(expected), total=sum(v for _, v in expected), keyed_sha=fingerprint(expected)
    )
    return metrics(initial), final, probe, pin


def exchange(
    adapter: Path,
    code: str,
    work: Path,
    role: str,
    path: str,
    body: bytes | None = None,
    *,
    as_json: bool = False,
) -> Row:
    # The plan cannot specify an interpreter, executable, environment, URL or script.
    if digest(adapter) != code:
        raise ValueError("Adapter changed")
    request: Row = dict(
        database=str(work),
        role=role,
        path=path,
        method="GET" if body is None else "POST",
        body=(body or b"").decode("ascii"),
    )
    if as_json:
        request["json"] = True
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as output:
        env = {
            k: os.environ[k]
            for k in ("SystemRoot", "WINDIR", "SYSTEMDRIVE", "LANG")
            if k in os.environ
        }
        env.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp)
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(adapter)],
            cwd=tmp,
            env=env,
            input=json.dumps(request).encode("ascii"),
            stdout=output,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=8,
        )
        if output.tell() > 2_000_000 or digest(adapter) != code:
            raise ValueError("Unexpected response or adapter changed")
        output.seek(0)
        result = decode(output.read())
    if type(result.get("status")) is not int or not 100 <= result["status"] <= 599:
        raise ValueError("Invalid response")
    return result


def image(fixture: Fixture) -> str:
    fixture.check()
    return hashlib.sha256(contents(fixture.work)).hexdigest()


def record_proof(pairs: list[tuple[int, int]], record: int) -> Row:
    if (
        len(pairs) > MAX_RECORDS
        or any(type(k) is not int or type(v) is not int for k, v in pairs)
        or len(dict(pairs)) != len(pairs)
    ):
        raise ValueError("Expected bounded unique integer records")
    values = dict(pairs)
    return dict(
        rows=len(pairs),
        keyed_sha=fingerprint(sorted(pairs)),
        present=record in values,
        target_sha=fingerprint(values.get(record)),
    )


def api_pairs(payload: Row, rule: RecordExpectations) -> list[tuple[int, int]]:
    rows: Any = payload
    for part in rule.api_rows:
        if not isinstance(rows, dict):
            raise ValueError("Missing record path")
        rows = rows[part]
    if (
        not isinstance(rows, list)
        or len(rows) > MAX_RECORDS
        or not all(isinstance(r, dict) for r in rows)
    ):
        raise ValueError("Missing complete record list")
    return [(r[rule.api_key], r[rule.api_value]) for r in rows]


def project_sequence(plan: FormSequence, fixture: Fixture, probe: Invariant, pin: Row) -> list[Row]:
    pairs: list[tuple[int, int]] = []
    first = plan.steps[0]
    previous = metrics(
        probe.observe(fixture.folder, pin, key=first.key, collect_pairs=pairs.extend)
    )
    steps = []
    for i, step in enumerate(plan.steps):
        pairs = expected_rows(step, pairs)
        if plan.expectations and max(previous["rows"], len(pairs)) > MAX_RECORDS:
            raise ValueError("Record readback exceeds the projection limit")
        final = dict(rows=len(pairs), total=sum(v for _, v in pairs), keyed_sha=fingerprint(pairs))
        steps.append(
            dict(
                format="local-form/3",
                plan=step.model_dump(),
                before=previous,
                after=final,
                sample_sha=fingerprint(step.synthetic()),
                **({"control": plan.controls[i]} if plan.controls else {}),
                **({"record": plan.expectations.binding(i)} if plan.expectations else {}),
            )
        )
        previous = final
    return steps


def run_sequence(
    plan: FormSequence,
    adapter: Path,
    fixture: Fixture,
    scope: Row,
    revision: str,
    probe: Invariant,
    pin: Row,
    exe: str,
    events: Row,
) -> None:
    previous = image(fixture)
    for step, bound in zip(plan.steps, scope["steps"], strict=True):
        if image(fixture) != previous:
            raise ValueError("Copy changed between actions")
        item: Row = dict(gaps=[], starting_image=previous)
        events["steps"].append(item)
        run(
            step,
            adapter,
            fixture,
            bound,
            revision,
            probe,
            pin,
            exe,
            item,
            expected_image=previous,
            expectations=plan.expectations,
        )
        if evaluate(bound, item)["business"] != "PASS" or item["gaps"]:
            events["gaps"].append("sequence_stopped")
            break
        previous = item["submitted_image"]
        if image(fixture) != previous:
            raise ValueError("Copy changed after submission")


def run(
    plan: FormPlan,
    adapter: Path,
    fixture: Fixture,
    scope: Row,
    rev: str,
    probe: Invariant,
    pin: Row,
    executable: str,
    events: Row,
    client: bytes | None = None,
    expected_image: str | None = None,
    expectations: RecordExpectations | None = None,
) -> None:
    from playwright.sync_api import sync_playwright

    def get(path: str, mime: str) -> str:
        fixture.check()
        result = exchange(adapter, rev, fixture.work, plan.role, path)
        if (
            result["status"] != 200
            or result["media"] != mime
            or not isinstance(result["body"], str)
        ):
            raise ValueError("Unexpected GET")
        return str(result["body"])

    def post(data: bytes) -> int:
        fixture.check()
        matches = fixture.matches() if expected_image is None else image(fixture) == expected_image
        if "posts" in events or not matches or digest(adapter) != rev:
            raise ValueError("No duplicate or stale writes")
        if client is not None:
            if not json_matches(plan, data):
                events["request"] = "MISMATCH"
                raise ValueError("The browser JSON differs from the approved inputs")
            events["request"] = "MATCH"
        events["posts"] = 1
        return int(
            exchange(
                adapter, rev, fixture.work, plan.role, plan.submit, data, as_json=client is not None
            )["status"]
        )

    def observe(phase: str, page: FormBrowser) -> None:
        observations: Row = {}
        events[phase] = observations
        start = digest(fixture.work)
        sources = ["ui", "api", "database"]
        if plan.journey:
            sources.insert(1, "result_page")
        for source in sources:
            try:
                if plan.journey and source in ("ui", "result_page"):
                    result = source == "result_page"
                    path = plan.journey.result if result else plan.page
                    viewer = FormBrowser(browser, plan) if result else page
                    entry_html = get(plan.journey.entry, "text/html")
                    if digest(fixture.work) != start:
                        raise ValueError("Entry modified the fixture")
                    observations[source] = viewer.read(
                        partial(get, path, "text/html"),
                        entry=entry_html,
                        result=result,
                    )
                    observations[source + "_link"] = viewer.followed
                    if result and expectations:
                        observations["page_records"] = record_proof(
                            read_pairs(viewer.page, expectations), plan.record
                        )
                elif source == "ui":
                    observations["ui"] = page.read(get(plan.page, "text/html"))
                elif source == "api":
                    match = Match(step=1, path=plan.api_field, database=plan.metric)
                    payload = decode(get(plan.readback, "application/json").encode())
                    value = match.extract(payload)
                    if value is None:
                        raise ValueError("Missing integer")
                    observations["api"] = value
                    if expectations:
                        observations["api_records"] = record_proof(
                            api_pairs(payload, expectations), plan.record
                        )
                else:
                    fixture.check()
                    pairs: list[tuple[int, int]] = []
                    observations["database"] = metrics(
                        probe.observe(
                            fixture.folder,
                            pin,
                            key=plan.key,
                            collect_pairs=pairs.extend if expectations else None,
                        )
                    )
                    if expectations:
                        observations["database_records"] = record_proof(pairs, plan.record)
            except Exception:
                if expectations and source in ("result_page", "api") and source in observations:
                    source = "page_records" if source == "result_page" else "api_records"
                events["gaps"].append(phase + "_" + source + "_unavailable")
            if digest(fixture.work) != start:
                observations["read_only"] = False
                events["gaps"].append(phase + "_unexpected_write")
                return
        observations["read_only"] = digest(fixture.work) == start

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, timeout=15000)
        try:
            entry = FormBrowser(browser, plan, client)
            observe("before", entry)
            if not evaluate(scope, events)["ready"]:
                events["gaps"].append("starting_state_unconfirmed")
                return
            try:
                if "control" in scope:
                    from testos_gui.form_scan import inspect_form

                    events["control"] = fingerprint(inspect_form(entry.page).model_dump())
                    if events["control"] != scope["control"]:
                        events["gaps"].append("control_changed")
                        return
                events["response"] = entry.submit(post)
            except Exception:
                if client is not None:
                    events.setdefault(
                        "request", "REPEATED" if entry.attempts > 1 else "UNCONFIRMED"
                    )
                events["gaps"].append("submission_unconfirmed")
            if client is not None:
                events["attempts"] = entry.attempts
            if "posts" in events:
                if expected_image is not None:
                    events["submitted_image"] = image(fixture)
                # Independent browser context and freshly constructed application per read.
                observe("after", FormBrowser(browser, plan, client))
                if plan.operation == "reject":
                    events["unchanged_image"] = fixture.matches()
        finally:
            browser.close()


def comparison(original: Row, candidate: Row) -> Row:
    """Compare validated checks only. Never change the candidate or its release decision."""
    old, new = original["result"]["checks"], candidate["result"]["checks"]
    fixed, remaining, newly_blocked, unresolved = [], [], [], []
    for key in sorted(set(old) | set(new)):
        if old.get(key) == "BLOCK":
            if new.get(key) == "PASS":
                fixed.append(key)
            elif new.get(key) == "BLOCK":
                remaining.append(key)
            else:
                unresolved.append(key)
        elif new.get(key) == "BLOCK":
            newly_blocked.append(key)
    return dict(
        original=original["id"],
        original_recovery=original["evidence"]["recovery"],
        recovery=candidate["evidence"]["recovery"],
        now_passing=fixed,
        still_blocked=remaining,
        newly_blocked=newly_blocked,
        unconfirmed=unresolved,
    )


def read_result(root: Path, rid: str, sha: str, *, diff: Row | None = None) -> Row:
    if not re.fullmatch("[a-f0-9]{32}", rid) or not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Invalid identity")
    path = home(root) / "form-checks" / rid / "report.json"
    regular(path)
    if path.stat().st_size > 65536:
        raise ValueError("Oversize evidence")
    result = decode(path.read_bytes())
    if (
        fingerprint(result) != sha
        or result["id"] != rid
        or result["format"] not in ("local-form/1", "local-form/2", "local-form/3", "local-form/4")
    ):
        raise ValueError("Evidence changed")

    def checked_approval(file: Path, item: Row) -> None:
        approved = file.with_name("approved.json")
        regular(approved)
        if approved.stat().st_size > 65536:
            raise ValueError("Oversize approval")
        fields: tuple[str, ...] = ("id", "original", "format", "scope", "adapter_sha", "started")
        if item["scope"]["format"] != item["format"]:
            raise ValueError("Unexpected scope format")
        journey = item["scope"]["plan"].get("journey")
        if (item["format"] == "local-form/3") != bool(journey):
            raise ValueError("Missing or unexpected journey")
        if item["format"] == "local-form/2" or (journey and "client" in item["scope"]):
            if not re.fullmatch("[a-f0-9]{64}", item["client_sha"]) or not item["scope"]["client"]:
                raise ValueError("Missing client evidence")
            fields += ("client_sha",)
        if not all(k in item for k in fields) or decode(approved.read_bytes()) != {
            key: item[key] for key in fields
        }:
            raise ValueError("Approval evidence changed")
        if item["evidence"].get("recovery") not in ("RESTORED", "UNCHANGED", "FAILED", "NOT_RUN"):
            raise ValueError("Invalid recovery evidence")
        if item["format"] == "local-form/4":
            sequence = FormSequence.model_validate(item["scope"]["plan"])
            if any(
                bound.get("sample_sha") != fingerprint(step.synthetic())
                for step, bound in zip(sequence.steps, item["scope"]["steps"], strict=True)
            ):
                raise ValueError("Sequence inputs changed")
            return
        plan = FormPlan.model_validate(item["scope"]["plan"])
        if journey and item["scope"].get("sample_sha") != fingerprint(plan.synthetic()):
            raise ValueError("Generated inputs changed")

    checked_approval(path, result)
    if result["result"] != evaluate(result["scope"], result["evidence"]):
        raise ValueError("Verdict changed")
    if parent := result["original"]:
        if parent["id"] == rid or not re.fullmatch("[a-f0-9]{32}", parent["id"]):
            raise ValueError("Invalid parent")
        source = path.parent.parent / parent["id"] / "report.json"
        regular(source)
        if source.stat().st_size > 65536:
            raise ValueError("Oversize original")
        old = decode(source.read_bytes())
        if (
            fingerprint(old) != parent["sha"]
            or old["id"] != parent["id"]
            or old["original"]
            or old["scope"] != result["scope"]
            or old["result"] != evaluate(old["scope"], old["evidence"])
            or old["result"]["gate"] != "BLOCK"
        ):
            raise ValueError("Original is not comparable")
        checked_approval(source, old)
        if diff is not None and result["format"] == "local-form/4":
            diff["comparison"] = comparison(old, result)
    return result


def check(
    root: Path,
    plan: FormPlan | FormSequence,
    adapter: Path,
    key: str,
    approved: str,
    original: str = "",
    original_sha: str = "",
    *,
    client_script: Path | None = None,
    expected_revision: str | None = None,
    expected_fixture: Row | None = None,
) -> Row:
    if type(plan) not in (FormPlan, FormSequence):
        raise ValueError("Use an approved top-level plan")
    plan = parse_form(plan.model_dump())
    if isinstance(plan, FormSequence) and client_script is not None:
        raise ValueError("Sequences support native forms only")
    root = root.resolve(strict=True)
    adapter = adapter.absolute()
    if (
        adapter.parent != root
        or adapter.suffix != ".py"
        or adapter.stat().st_size > 256_000
        or bool(original) != bool(original_sha)
    ):
        raise ValueError("Select a reviewed project-root Python test adapter")
    revision = digest(adapter)
    client = client_bundle(root, client_script) if client_script is not None else None
    client_pin = {"client_sha": hashlib.sha256(client).hexdigest()} if client else {}
    engine, exe = browser_pin()
    fixture = Fixture(root, key)
    with fixture.exclusive():
        if fixture.pending.exists() or not fixture.matches():
            raise ValueError("Finish recovery first")
        before, after, probe, pin = oracle(
            plan.steps[0] if isinstance(plan, FormSequence) else plan, fixture
        )
        if (expected_revision is not None and revision != expected_revision) or (
            expected_fixture is not None and fixture.binding != expected_fixture
        ):
            raise ValueError("Registered adapter or fixture changed")
        scope: Row = dict(
            format="local-form/1",
            plan=plan.model_dump(),
            fixture=fixture.binding,
            adapter=adapter.name,
            python=sys.version,
            browser=engine,
            before=before,
            after=after,
        )
        if client_script is not None:
            scope["format"] = "local-form/2"
            scope["client"] = dict(
                file=client_script.name, route=CLIENT_URL, transport="json", capture_ms=CAPTURE_MS
            )
        if isinstance(plan, FormSequence):
            scope["format"] = "local-form/4"
            scope["steps"] = project_sequence(plan, fixture, probe, pin)
            scope["after"] = scope["steps"][-1]["after"]
        elif plan.journey:
            scope["format"] = "local-form/3"
            scope["sample_sha"] = fingerprint(plan.synthetic())
        parent = None
        if original:
            previous = read_result(root, original, original_sha)
            if (
                previous["scope"] != scope
                or previous["original"]
                or previous["result"]["gate"] != "BLOCK"
            ):
                raise ValueError("Expected the original failure under this plan")
            parent = dict(id=original, sha=original_sha)
        rid = approved.partition(".")[0] if approved else uuid4().hex
        if not re.fullmatch("[a-f0-9]{32}", rid):
            raise ValueError("Invalid ticket")
        approval = (
            rid
            + "."
            + fingerprint(
                dict(id=rid, scope=scope, revision=revision, original=parent, **client_pin)
            )
        )
        if not approved:
            return dict(
                status="PREVIEW",
                scope=scope,
                adapter_sha=revision,
                original=parent,
                effect=(
                    NOTE.replace("One POST", f"Up to {len(plan.steps)} POSTs").replace(
                        "five", str(11 * len(plan.steps))
                    )
                    if isinstance(plan, FormSequence)
                    else NOTE.replace("five", "eleven")
                    if plan.journey
                    else NOTE
                )
                + (
                    " Runs the pinned JavaScript offline. Checks exactly one JSON request before "
                    "dispatch. Review script and synthetic data first."
                    if client
                    else ""
                ),
                **client_pin,
                approve=approval,
            )
        if approval != approved:
            raise ValueError("Approval changed")
        folder = home(root) / "form-checks" / rid
        folder.parent.mkdir(exist_ok=True)
        if folder.parent.resolve() != folder.parent:
            raise ValueError("Unexpected archive")
        folder.mkdir(exist_ok=False)
        events: Row = dict(gaps=[], recovery="NOT_RUN")
        record: Row = dict(
            format=scope["format"],
            scope=scope,
            id=rid,
            adapter_sha=revision,
            original=parent,
            started=datetime.now(UTC).isoformat(),
            **client_pin,
        )
        save(folder / "approved.json", record)
        started = time.monotonic()
        try:
            fixture.begin(rid)
            try:
                if isinstance(plan, FormSequence):
                    events["steps"] = []
                    run_sequence(plan, adapter, fixture, scope, revision, probe, pin, exe, events)
                else:
                    run(plan, adapter, fixture, scope, revision, probe, pin, exe, events, client)
            except (Exception, KeyboardInterrupt):
                events["gaps"].append("interrupted")
            finally:
                try:
                    events["recovery"] = fixture.restore()
                except (Exception, KeyboardInterrupt):
                    events["recovery"] = "FAILED"
                    events["gaps"].append("fixture_recovery_required")
        finally:
            record.update(
                evidence=events,
                result=evaluate(scope, events),
                duration_ms=int((time.monotonic() - started) * 1000),
            )
            save(folder / "report.json", record)
    return dict(record, sha=fingerprint(record), folder=str(folder))


def emit(result: Row) -> None:
    typer.echo(json.dumps(result, indent=2))
    if "result" in result:
        raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["result"]["gate"], 2))


def form_check(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    adapter: Annotated[
        Path,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="Trusted local Python harness. Runs with your OS privileges.",
        ),
    ],
    fixture: Annotated[str, typer.Option()],
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option(""),
    original: str = typer.Option(""),
    original_sha: str = typer.Option(""),
    workflow: bool = typer.Option(
        False, "--workflow", help="Save a local workflow reference on preview only."
    ),
    client_script: Path | None = typer.Option(
        None, exists=True, dir_okay=False, help="Reviewed offline JavaScript bundle for JSON forms."
    ),
) -> None:
    """Preview or run isolated, ordered form submissions. Never targets a URL."""
    try:
        if file.stat().st_size > 65536:
            raise ValueError("Plan too large")
        plan = parse_form(decode(file.read_bytes()))
        if workflow and (
            approve
            or original
            or not isinstance(plan, FormSequence)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}\.py", adapter.name)
        ):
            raise ValueError("Export only a new sequence preview")
        result = check(
            project,
            plan,
            adapter,
            fixture,
            approve,
            original,
            original_sha,
            client_script=client_script,
        )
        if workflow:
            from .form_workflow import register

            result["workflow"] = register(project, result)
    except FAILURES as exc:
        raise typer.BadParameter(
            "Check plan, trusted adapter, clean fixture and fresh approval"
        ) from exc
    emit(result)


def form_result(
    run_id: Annotated[str, typer.Argument()],
    sha: Annotated[str, typer.Option()],
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
) -> None:
    """Re-evaluate one pinned form result and original failure. Does not execute project code."""
    try:
        extra: Row = {}
        result = read_result(project, run_id, sha, diff=extra)
        if result["format"] == "local-form/4":
            from .form_workflow import record_review

            extra.update(record_review(result))
    except FAILURES as exc:
        raise typer.BadParameter("Missing, changed or incomplete evidence") from exc
    emit(
        dict(
            id=run_id,
            sha=sha,
            result=result["result"],
            recovery=result["evidence"]["recovery"],
            **extra,
        )
    )
