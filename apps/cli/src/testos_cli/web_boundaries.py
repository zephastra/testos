"""Preview and approve a separate boundary trial. No authorization inherited from prior runs."""

import asyncio
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import typer
from testos_contracts import web_boundaries as contract
from testos_contracts import web_flow
from testos_evidence import FileSystemEvidenceStore
from testos_gui import web_boundaries as driver
from testos_gui import web_exercise as tools
from testos_gui import web_flow as lifecycle
from testos_gui import web_json
from testos_gui.web_check import Missing
from testos_kernel import web_boundaries as rules
from testos_kernel import web_exercise as core
from testos_kernel import web_flow as kernel
from testos_kernel import web_json as json_rules

from .agent_hook import write as replace_file
from .local_api import decode
from .local_fixture import regular
from .local_retest import read, write
from .project_scan import fingerprint
from .web_check import ERRORS, echo, secrets_for
from .web_session import load as load_session
from .web_session import session_engine

Row = dict[str, Any]


def pinned(path: Path, sha: str) -> Row:
    regular(path.absolute())
    if path.stat().st_size > 1024 * 1024:
        raise ValueError
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError
    return decode(raw)


def boundary_asset(
    plan: Path,
    receipt: Path,
    sha: str,
    out: Path,
    absence: Path | None = None,
    absence_sha: str = "",
) -> None:
    """Preserve an observed failure and its reviewed inputs as an offline regression asset."""
    try:
        spec = contract.Boundaries.model_validate(read(plan.absolute()))
        prior = pinned(receipt, sha)
        if (
            prior["format"] != "web-boundaries-receipt/1"
            or prior["scope"] != "UI_ONLY"
            or prior["plan"] != fingerprint(spec.model_dump())
            or prior["gate"] != "BLOCK"
            or rules.verdict(prior) != "BLOCK"
            or bool(absence) != bool(absence_sha)
        ):
            raise ValueError
        if absence:
            proof = pinned(absence, absence_sha)
            matches = [c for c in proof["checks"] if c["parent"] == sha]
            if (
                proof["writes"] != []
                or proof["result"] != "ABSENCE_VERIFIED"
                or proof["remaining"] != 0
                or len(matches) != 1
                or matches[0]["rows"] != prior["baseline_rows"]
                or not all(
                    matches[0].get(k) is True
                    for k in (
                        "fresh_list",
                        "identity",
                        "list_verified",
                        "unchanged_neighbors",
                        "response_unchanged_neighbors",
                        "search_read",
                        "query_verified",
                    )
                )
            ):
                raise ValueError
        elif prior["cleanup"] != "ABSENCE_VERIFIED":
            raise ValueError
        asset = dict(
            format="web-boundary-asset/1",
            plan=spec.model_dump(),
            parent=sha,
            auth_plan=prior["auth_plan"],
            engine=prior["engine"],
            absence=absence_sha or None,
            failure=prior["stop"],
            stage=prior["stage"],
            prefix=prior.get("confirmed_prefix", {}).get("length"),
        )
        write(out.absolute(), asset)
        echo(
            dict(
                asset_sha=hashlib.sha256(out.read_bytes()).hexdigest(),
                parent=sha,
                failure=asset["failure"],
                execution="NOT_RUN",
            )
        )
    except ERRORS:
        raise typer.BadParameter(
            "Expected a matching failure, plan and verified absence."
        ) from None


def boundaries(
    plan: Path, out: Path, approve: str = "", sign_in: Path | None = None, asset_sha: str = ""
) -> None:
    """Check required input, duplicate rejection, simulated failure and exact text round trip."""
    try:
        prior = pinned(plan, asset_sha) if asset_sha else None
        spec = contract.Boundaries.model_validate(
            prior["plan"] if prior is not None else read(plan.absolute())
        )
        scope = spec.flow
        login = load_session(sign_in) if sign_in else None
        out = out.absolute()
        if (
            out != out.resolve()
            or out.exists()
            or any(os.getenv(k) for k in ("DEBUG", "PWDEBUG", "DEBUGP"))
            or login
            and (
                scope.local
                or not login.site.login
                or login.site.login.mode != "form"
                or login.site.origin != scope.origin
            )
        ):
            raise ValueError
        pin, exe = session_engine(False)
        pin["boundaries"] = fingerprint(
            [
                hashlib.sha256(Path(str(m.__file__)).read_bytes()).hexdigest()
                for m in (
                    contract,
                    web_flow,
                    driver,
                    lifecycle,
                    tools,
                    web_json,
                    rules,
                    kernel,
                    core,
                    json_rules,
                    sys.modules[__name__],
                )
            ]
        )
        request = dict(
            format="web-boundaries-receipt/1",
            scope="UI_ONLY",
            auth_plan=fingerprint(login.model_dump()) if login else None,
            plan=fingerprint(spec.model_dump()),
            engine=pin,
            output=fingerprint(str(out)),
        )
        history = None
        if prior is not None:
            if (
                prior["format"] != "web-boundary-asset/1"
                or prior["auth_plan"] != request["auth_plan"]
            ):
                raise ValueError
            history = dict(
                asset=asset_sha,
                parent=prior["parent"],
                original_stop=prior["failure"],
                same_engine=prior["engine"] == pin,
                absence=prior["absence"],
            )
            request["history"] = history
        digest = fingerprint(request)
        if not approve:
            echo(
                dict(
                    approval=digest,
                    history=history,
                    plan=spec.model_dump(),
                    auth_plan=request["auth_plan"],
                    effects=[
                        "empty and spaces (never sent)",
                        "create",
                        "duplicate (one owned key only)",
                        "simulated update 503 (never sent)",
                        "update",
                        "delete",
                    ],
                    cleanup="One verified key only, up to 90 extra seconds for recovery.",
                )
            )
            return
        if approve != digest:
            raise ValueError
        auth = None
        if login:
            credentials = secrets_for(login.site, "", "")
            if not credentials:
                raise ValueError
            auth = (login, credentials)
        out.mkdir(mode=0o700)
        record: Row = dict(
            **request,
            approval=digest,
            started=datetime.now(UTC).isoformat(),
            map=[],
            checks=[],
            cases=[],
            sent=[],
            statuses={},
            baseline=False,
            errors={},
            gaps={},
            console_errors=0,
            cleanup="NOT_NEEDED",
            cleanup_attempted=False,
            stop="interrupted",
            search=True,
            observer_errors=0,
            stage="baseline",
        )
        write(out / "approval.json", dict(**request, approval=digest))

        def save(row: Row) -> None:
            replace_file(out / "checkpoint.json", json.dumps(row, allow_nan=False))

        def journal(prefix: str) -> None:
            write(out / "recovery.json", dict(plan=request["plan"], synthetic_prefix=prefix))

        save(record)
        try:
            asyncio.run(driver.run(spec, exe, record, save, journal, auth))
        except (core.Stop, Missing) as exc:
            record["stop"] = str(exc)
        except TimeoutError:
            record["stop"] = "time_budget"
        except KeyboardInterrupt:
            record["stop"] = "interrupted"
        except Exception as exc:
            record.update(stop="browser_incomplete", exception=type(exc).__name__)
        for case in record["cases"]:
            case["gate"] = rules.result(case)
        record.update(gate=rules.verdict(record), finished=datetime.now(UTC).isoformat())
        if prior is not None:
            record["comparison"] = rules.compare(prior, record)
        save(record)
        receipt = FileSystemEvidenceStore(out.parent).write_text(
            out.name, "receipt.json", json.dumps(record, allow_nan=False), redact=False
        )
        echo(
            dict(
                gate=record["gate"],
                stop=record["stop"],
                stage=record["stage"],
                cases={case["kind"]: case["gate"] for case in record["cases"]},
                cleanup=record["cleanup"],
                receipt=receipt.sha256,
                comparison=record.get("comparison"),
            )
        )
        if record["gate"] != "PASS":
            raise typer.Exit(1 if record["gate"] == "BLOCK" else 3)
    except typer.Exit:
        raise
    except ERRORS:
        raise typer.BadParameter("Check approval, isolated flow, sample and session.") from None
