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


def scaffold(dest: Path) -> None:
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


def command(action: str, name: str) -> None:
    if not name:
        raise ValueError("Specify the pack directory")
    root = Path(name).absolute()
    if action == "scaffold":
        scaffold(root)
    result = inspect(root)
    typer.echo(json.dumps(result))
    if not result["required_ready"]:
        raise typer.Exit(2)
