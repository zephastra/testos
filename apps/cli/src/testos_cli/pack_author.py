"""Author and validate a portable set of local checks without running project code."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer
from testos_driver_sdk.check_pack import CheckPack

from . import check_pack, trace_check
from .local_retest import write
from .state_check import ERRORS

STARTERS = ("transfer_trace", "recovery_trace", "route_trace", "delivery_trace", "outage_trace")
# Explicitly allow only pure, built-in comparisons in the authoring harness.
PREVIEW = frozenset(
    {
        "delivery_trace",
        "transfer_trace",
        "reconcile_trace",
        "queue_trace",
        "sequence_trace",
        "latency_trace",
        "sustained_trace",
        "endurance_trace",
        "process_trace",
        "resources_trace",
        "api_shape_trace",
        "idempotency_trace",
    }
)


def example(method: str) -> tuple[dict[str, Any], dict[str, Any]]:
    if method not in STARTERS:
        raise ValueError("Unknown starter")
    ref: dict[str, Any] = dict(
        opening=[dict(key=1, balance=50), dict(key=2, balance=10)],
        transfers=[dict(op=7, debit=1, credit=2, amount=4)],
    )
    data: dict[str, Any] = dict(
        closed=True,
        before=ref["opening"],
        after=[dict(key=1, balance=46), dict(key=2, balance=14)],
        entries=[dict(op=7, key=1, change=-4), dict(op=8, key=2, change=4)],
    )
    if method == "delivery_trace":
        from .delivery_check import SOURCES

        ref = dict(operations=[dict(op=1, value=17)], deadline_ms=100)
        data = {
            source: dict(
                closed=True,
                until_ms=150,
                events=[dict(op=1, value=16 if source == "cache" else 17, at_ms=20, success=True)],
            )
            for source in SOURCES
        }
    if method == "outage_trace":
        ref = dict(faults=["offline", "lost_ack", "slow_ack"], timeout_ms=15, delay_ms=70)
        data = dict(retry=True, deduplicate=False)
    if method == "recovery_trace":
        ref["cuts"] = [
            dict(transaction=1, point=p) for p in ("after_debit", "before_commit", "after_commit")
        ]
        data = dict(atomic=False, deduplicate=False, retry=True)
    if method == "route_trace":
        ref = dict(
            seed=7,
            jitter_mm=0,
            target_x_mm=1000,
            target_y_mm=0,
            obstacle_x_mm=500,
            obstacle_y_mm=0,
            radius_mm=100,
            ticks=400,
            max_speed_mm_s=1400,
            stop_mm_s=5,
            barriers=[dict(x_mm=500, y_mm=-400, end_x_mm=500, end_y_mm=0, radius_mm=90)],
            checkpoints=[dict(x_mm=500, y_mm=400, radius_mm=70, deadline=225)],
            mass_g=1000,
        )
        data = dict(
            forces=[
                dict(ticks=100, x_mn=x, y_mn=y) for x, y in [(0, 0), (1000, 0), (-1000, 0), (0, 0)]
            ]
        )
    return dict(method=method, reference=ref, limit=2 if method == "route_trace" else 0), data


def exchange(action: str, root: Path, archive: Path, digest: str) -> None:
    from testos_driver_sdk.check_pack import Bundle

    from .local_retest import read
    from .project_scan import fingerprint

    if action == "bundle":
        if archive.exists() or archive.resolve() != archive:
            raise ValueError("Choose a new bundle file")
        package = Bundle(format="testos-bundle/1", pack=check_pack.manifest(root))
    else:
        package = Bundle.model_validate(read(archive))
    for rule in package.pack.checks:
        trace_check.validate_reference(check_pack.capability(rule), rule.reference)
    doc = package.model_dump()
    pin = fingerprint(doc)
    status = "PREVIEW"
    if action == "bundle":
        if digest and pin != digest:
            raise ValueError("Reviewed rules changed")
        if len(json.dumps(doc, allow_nan=False).encode()) > 1024 * 1024:
            raise ValueError("Oversize bundle")
        write(archive, doc)
        status = "EXPORTED"
    elif digest:
        if pin != digest or root.resolve() != root:
            raise ValueError("Changed bundle or unsafe destination")
        root.mkdir(mode=0o700)
        write(root / "schema.json", CheckPack.model_json_schema())
        write(root / check_pack.NAME, doc["pack"])
        status = "IMPORTED"
    typer.echo(
        json.dumps(
            dict(
                status=status,
                digest=pin,
                checks=[
                    dict(method=c.method, version=c.version, required=c.required)
                    for c in package.pack.checks
                ],
                execution="NOT_RUN",
                includes_observations=False,
            )
        )
    )


def scaffold(dest: Path, starter: str = "") -> None:
    if starter:
        consumers = starter == "delivery_consumers"
        sequential = starter == "delivery_sequence"
        join = starter == "delivery_join"
        network = starter == "network_recovery"
        method = "delivery_trace" if consumers or sequential or join else starter
        rule, data = example("outage_trace" if network else method)
        if network:
            rule["reference"]["faults"] = ["tcp_drop", "tcp_delay"]
        if join:
            events = [dict(op=i, value=i * 10) for i in (1, 2, 3)]
            rule["reference"].update(operations=events, precedence=[[1, 3], [2, 3]])
            for name, stream in data.items():
                stream["events"] = [
                    dict(row, at_ms=at, success=True)
                    for row, at in zip(
                        events, [20, 80 if name == "worker" else 10, 60], strict=True
                    )
                ]
        if sequential:
            events = [dict(op=1, value=17), dict(op=2, value=23)]
            rule["reference"].update(operations=events, sequential=True)
            for name, stream in data.items():
                stream["events"] = [
                    dict(row, at_ms=at, success=True)
                    for row, at in zip(events, [80 if name == "cache" else 10, 60], strict=True)
                ]
        if consumers:
            # Same counts. Only the event sequence exposes the defects.
            events = [dict(op=i, value=i * 10) for i in (1, 2, 3)]
            rule["reference"].update(
                operations=events, consumers=["rabbitmq", "kafka"], ordered=True
            )
            for stream in data.values():
                stream["events"] = [
                    dict(row, at_ms=10 + i, success=True) for i, row in enumerate(events)
                ]
            data["consumers"] = dict(
                rabbitmq=dict(closed=True, events=[events[0], events[0], events[2]]),
                kafka=dict(closed=True, events=list(reversed(events))),
            )
        if dest.resolve() != dest:
            raise ValueError("Choose a fresh folder")
        dest.mkdir(mode=0o700)
        write(dest / "schema.json", CheckPack.model_json_schema())
        write(dest / check_pack.NAME, dict(format="testos-checks/1", checks=[rule]))
        write(check_pack.file(dest, 1), data)
        if network:
            from .outage_check import Scenario, Strategy

            write(dest / "reference.schema.json", Scenario.model_json_schema())
            write(dest / "observation.schema.json", Strategy.model_json_schema())
        if consumers or sequential or join:
            from .delivery_check import Contract, Observation

            write(dest / "reference.schema.json", Contract.model_json_schema())
            write(dest / "observation.schema.json", Observation.model_json_schema())
        if consumers or sequential or join or starter in PREVIEW:
            write(dest / "expectations.json", dict(outcomes=["BLOCK"]))
        return
    if dest.resolve() != dest:
        raise ValueError("New local directory required")
    dest.mkdir(mode=0o700)
    write(dest / "schema.json", CheckPack.model_json_schema())
    write(
        dest / check_pack.NAME,
        dict(
            format="testos-checks/1",
            checks=[
                dict(
                    method="reconcile_trace",
                    limit=0,
                    reference=dict(records=[dict(key=1, before=50, after=52, movements=[2])]),
                ),
                dict(
                    method="queue_trace", required=False, limit=200, reference=dict(submitted=["1"])
                ),
            ],
        ),
    )
    write(dest / "expectations.json", dict(outcomes=["BLOCK", "PASS"]))
    # Intentionally inconsistent movement sequence. No implicit run or authorization.
    write(
        check_pack.file(dest, 1),
        dict(
            closed=True,
            records=[dict(key=1, before=50, after=52)],
            events=[dict(key=1, change=3), dict(key=1, change=-1)],
        ),
    )
    write(
        check_pack.file(dest, 2),
        dict(closed=True, deliveries=[dict(id="1", elapsed_ms=23, success=True)]),
    )


def inspect(root: Path) -> dict[str, Any]:
    pack = check_pack.manifest(root)
    inventory = check_pack.inventory(root, pack)
    rows = []
    for i, c in enumerate(pack.checks, 1):
        row: dict[str, Any] = dict(index=i, method=c.method, required=c.required)
        stage = "check_sources"
        try:
            row["revision"] = check_pack.code_id(c, inventory)
            stage = "check_runtime"
            scope = check_pack.capability(c)
            row["runtime"] = trace_check.method_pin(scope)
            stage = "refresh_observation"
            _, sample = check_pack.subject(root, i, c, inventory)
            stage = "check_observation_schema"
            trace_check.validate_sample(scope, sample)
            row["ready"] = True
        except (*ERRORS, ImportError):
            row.update(ready=False, next_step=stage)
        rows.append(row)
    return dict(
        format=pack.format,
        asset=check_pack.revision(pack),
        checks=rows,
        required_ready=all(r["ready"] for r in rows if r["required"]),
        execution="NOT_RUN",
        runtime_verified=False,
    )


def test_examples(root: Path) -> dict[str, Any]:
    from testos_driver_sdk.pack_tools import Expectations

    from .local_retest import read

    pack = check_pack.manifest(root)
    expected = Expectations.model_validate(read(root / "expectations.json"))
    files = check_pack.inventory(root, pack)
    if len(expected.outcomes) != len(pack.checks) or any(
        c.method not in PREVIEW for c in pack.checks
    ):
        raise ValueError("Expected one outcome per pure method")
    rows = []
    for i, (check, wanted) in enumerate(zip(pack.checks, expected.outcomes, strict=True), 1):
        scope = check_pack.capability(check)
        row: dict[str, Any] = dict(index=i, method=check.method, expected=wanted)
        try:
            _, sample = check_pack.subject(root, i, check, files)
            trace_check.validate_sample(scope, sample)
            facts = trace_check.observe(scope, check.reference, sample)
            actual = trace_check.verdict(scope, facts)
            row.update(actual=actual, match=actual == wanted)
            if scope.kind == "delivery":
                row["sources"] = facts.get("sources", {})
                if facts.get("sequence"):
                    row["sequence"] = facts["sequence"]
                if facts.get("consumers"):
                    row["consumers"] = facts["consumers"]
                if facts.get("retained"):
                    row["retained"] = facts["retained"]
                    row["expected_count"] = facts["operations"]
        except (*ERRORS, ImportError):
            row.update(match=False, next_step="check_sample_and_revision")
        rows.append(row)
    return dict(
        status="MATCH" if all(row["match"] for row in rows) else "MISMATCH",
        checks=rows,
        execution="NOT_RUN",
        release="UNDECIDED",
        example_only=True,
    )


def command(
    action: str, name: str, starter: str = "", archive: Path | None = None, digest: str = ""
) -> None:
    if not name:
        raise ValueError("Specify the pack directory")
    root = Path(name).absolute()
    if action == "review":
        from testos_driver_sdk.check_pack import Bundle
        from testos_driver_sdk.pack_tools import audit_changes

        from .local_retest import read
        from .project_scan import fingerprint

        if starter or digest:
            raise ValueError("Use an optional prior bundle")
        pack = check_pack.manifest(root)
        baseline = Bundle.model_validate(read(archive)).pack if archive else None
        for rule in pack.checks:
            trace_check.validate_reference(check_pack.capability(rule), rule.reference)
        doc = Bundle(format="testos-bundle/1", pack=pack).model_dump()
        if len(json.dumps(doc, allow_nan=False).encode()) > 1024 * 1024:
            raise ValueError("Oversize bundle")
        samples = all(c.method in PREVIEW for c in pack.checks)
        reviewed = (
            test_examples(root)["status"]
            if samples and (root / "expectations.json").is_file()
            else "NOT_RUN"
        )
        if check_pack.manifest(root) != pack:
            raise ValueError("Pack changed during review")
        typer.echo(
            json.dumps(
                dict(
                    status="REVIEW_REQUIRED",
                    digest=fingerprint(doc),
                    changes=audit_changes(baseline, pack),
                    examples=reviewed,
                    runtime_verified=False,
                    execution="NOT_RUN",
                    release="UNDECIDED",
                )
            )
        )
        if reviewed == "MISMATCH":
            raise typer.Exit(2)
        return
    if action == "compare":
        from testos_driver_sdk.check_pack import Bundle
        from testos_driver_sdk.pack_tools import differences

        from .local_retest import read

        if not archive or starter or digest:
            raise ValueError("Use a previous bundle")
        previous = Bundle.model_validate(read(archive))
        for rule in previous.pack.checks:
            trace_check.validate_reference(check_pack.capability(rule), rule.reference)
        changes = differences(previous.pack, check_pack.manifest(root))
        typer.echo(
            json.dumps(
                dict(
                    status="DRIFT" if changes else "MATCH",
                    changes=changes,
                    execution="NOT_RUN",
                    runtime_verified=False,
                )
            )
        )
        if changes:
            raise typer.Exit(2)
        return
    if action in ("bundle", "import"):
        if not archive or starter:
            raise ValueError("Specify --bundle-file")
        exchange(action, root, archive.absolute(), digest)
        return
    if archive or digest or (starter and action != "scaffold"):
        raise ValueError("Inapplicable pack option")
    if action == "scaffold":
        scaffold(root, starter)
    if action == "test":
        result = test_examples(root)
        typer.echo(json.dumps(result))
        if result["status"] != "MATCH":
            raise typer.Exit(2)
        return
    result = inspect(root)
    typer.echo(json.dumps(result))
    if not result["required_ready"]:
        raise typer.Exit(2)
