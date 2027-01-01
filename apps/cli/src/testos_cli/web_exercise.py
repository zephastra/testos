"""Operator-pinned interactive CRUD exercise on a recoverable, public test copy."""

import asyncio
import hashlib
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer
from testos_contracts import web_exercise as contract
from testos_evidence import FileSystemEvidenceStore
from testos_gui import web_exercise as driver
from testos_gui.web_check import Missing
from testos_kernel import web_exercise as kernel

from . import browser_case, local_fixture
from .agent_hook import write as replace_file
from .local_api import decode
from .local_retest import read, write
from .project_scan import fingerprint
from .web_check import ERRORS, echo
from .web_session import receive, session_engine

Row = dict[str, Any]
FORMAT = "web-exercise/1"


def register(app: typer.Typer) -> None:
    app.command("exercise")(exercise)
    app.command("exercise-verify")(verify)


def verified(plan: contract.Exercise, folder: Path, sha: str) -> Row:
    path = folder.absolute() / "receipt.json"
    local_fixture.regular(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError
    data = path.read_bytes()
    row = decode(data)
    if (
        hashlib.sha256(data).hexdigest() != sha
        or row["format"] != FORMAT
        or row["plan"] != fingerprint(plan.model_dump())
        or kernel.verdict(row) != row["gate"]
    ):
        raise ValueError
    return row


def verify(plan: Path, folder: Path, sha: str) -> None:
    """Recheck the original digest, plan and verdict without opening a browser."""
    try:
        row = verified(contract.Exercise.model_validate(read(plan.absolute())), folder, sha)
        echo(
            dict(
                gate=row["gate"],
                console_errors=row["console_errors"],
                checks=row["checks"],
                restoration=row["restoration"],
                parent=row["parent"],
                execution="NOT_RUN",
            )
        )
    except ERRORS:
        raise typer.BadParameter("Invalid receipt, plan or digest") from None


def exercise(
    plan: Path, out: Path, approve: str = "", previous: Path | None = None, sha: str = ""
) -> None:
    """Preview, then choose one JSON action per turn. Only synthetic local fixtures."""
    try:
        plan = plan.absolute()
        scope = contract.Exercise.model_validate(read(plan))
        out = out.absolute()
        cookie = os.environ.pop("TESTOS_COPY_COOKIE", "")
        if (
            plan != plan.resolve()
            or out != out.resolve()
            or out.exists()
            or bool(previous) != bool(sha)
            or any(os.getenv(k) for k in ("DEBUG", "PWDEBUG", "DEBUGP"))
        ):
            raise ValueError
        copy = local_fixture.Fixture(plan.parent, scope.fixture)
        pin, exe = session_engine(False)
        pin["exercise"] = fingerprint(
            [
                hashlib.sha256(Path(str(m.__file__)).read_bytes()).hexdigest()
                for m in (
                    contract,
                    driver,
                    kernel,
                    local_fixture,
                    browser_case,
                    sys.modules[__name__],
                )
            ]
        )
        request = dict(
            format=FORMAT,
            plan=fingerprint(scope.model_dump()),
            engine=pin,
            fixture=copy.binding,
            parent=sha or None,
            output=fingerprint(str(out)),
        )
        replay = None
        if previous:
            prior = verified(scope, previous, sha)
            if (
                prior["engine"] != pin
                or prior["fixture"] != copy.binding
                or prior["gate"] == "INCONCLUSIVE"
                or not prior["map"]
                or prior["restoration"] not in ("RESTORED", "UNCHANGED")
            ):
                raise ValueError
            replay = prior["map"]
        digest = fingerprint(request)

        def project() -> kernel.Rows:
            result = browser_case.read_projection(
                copy, scope.table, scope.key, {"sample": scope.value}
            )
            return [(k, row["sample"]) for k, row in result.items()]

        with copy.exclusive():
            if copy.pending.exists() or not copy.matches() or project():
                raise ValueError
            if not approve:
                echo(
                    dict(
                        scope=scope.model_dump(),
                        approval=digest,
                        parent=sha or None,
                        effect=(
                            "Public local copy only. Show captions, create one synthetic row, "
                            "reload, change, reload, delete, reload and reset the entire copy."
                        ),
                    )
                )
                return
            if approve != digest or bool(scope.cookie) != bool(cookie):
                raise ValueError
            out.mkdir(mode=0o700)
            rid = uuid4().hex
            write(out / "approval.json", dict(**request, approval=digest, id=rid))

            def save(row: Row) -> None:
                replace_file(out / "checkpoint.json", json.dumps(row, allow_nan=False))

            record: Row = dict(
                **request,
                approval=digest,
                id=rid,
                started=datetime.now(UTC).isoformat(),
                stop="interrupted",
                restoration="REQUIRED",
                map=[],
                checks=[],
                sent=[],
                errors={},
                console_errors=0,
                gaps={},
            )
            save(record)
            copy.begin(rid)
            try:
                asyncio.run(driver.run(scope, exe, cookie, receive, project, save, record, replay))
            except (kernel.Stop, Missing) as exc:
                record["stop"] = str(exc)
            except TimeoutError:
                record["stop"] = "time_budget"
            except (KeyboardInterrupt, Exception):
                record["stop"] = "browser_incomplete"
            finally:
                if (
                    not record.get("pending")
                    and set(record["sent"]) <= record.get("statuses", {}).keys()
                ):
                    try:
                        record["restoration"] = copy.restore()
                    except (*ERRORS, sqlite3.Error):
                        record["gaps"]["recovery"] = 1
                save(record)
            record.update(gate=kernel.verdict(record), finished=datetime.now(UTC).isoformat())
            receipt = FileSystemEvidenceStore(out.parent).write_text(
                out.name, "receipt.json", json.dumps(record, allow_nan=False), redact=False
            )
            echo(
                dict(
                    gate=record["gate"],
                    checks=record["checks"],
                    sent=record["sent"],
                    stop=record["stop"],
                    gaps=record["gaps"],
                    errors=record["errors"],
                    console_errors=record["console_errors"],
                    restoration=record["restoration"],
                    receipt=receipt.sha256,
                    parent=record["parent"],
                )
            )
            if record["gate"] != "PASS":
                raise typer.Exit(1 if record["gate"] == "BLOCK" else 3)
    except typer.Exit:
        raise
    except (*ERRORS, sqlite3.Error):
        raise typer.BadParameter(
            "Check browser, public plan, empty managed copy, recovery, cookie and approval."
        ) from None
