"""Compile field bindings from an intercepted form before a separately approved run."""

import asyncio
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import typer
from testos_contracts import web_draft as contract
from testos_evidence import FileSystemEvidenceStore
from testos_gui import web_draft as driver
from testos_gui import web_exercise, web_flow
from testos_kernel import web_draft as rules
from testos_kernel import web_json
from testos_kernel.web_exercise import Stop

from .agent_hook import write as replace_file
from .local_retest import read, write
from .project_scan import fingerprint
from .web_boundaries import pinned
from .web_check import ERRORS, echo, secrets_for
from .web_session import load, session_engine


def form_draft(
    intent: Path,
    sign_in: Path,
    out: Path,
    approve: str = "",
    draft: Path | None = None,
    sha: str = "",
) -> None:
    """Observe one blocked request or execute its exact reviewed bindings on a fresh record."""
    try:
        spec = contract.FormIntent.model_validate(read(intent.absolute()))
        login = load(sign_in)
        out = out.absolute()
        if (
            login.site.origin != spec.origin
            or not login.site.login
            or login.site.login.mode != "form"
            or bool(draft) != bool(sha)
            or out.resolve() != out
            or out.exists()
            or any(os.getenv(k) for k in ("DEBUG", "PWDEBUG", "DEBUGP"))
        ):
            raise ValueError
        pin, exe = session_engine(False)
        pin["form"] = fingerprint(
            [
                hashlib.sha256(Path(str(m.__file__)).read_bytes()).hexdigest()
                for m in (
                    sys.modules[__name__],
                    contract,
                    rules,
                    driver,
                    web_flow,
                    web_json,
                    web_exercise,
                )
            ]
        )
        base = dict(
            plan=fingerprint(spec.model_dump(exclude_none=True)),
            auth=fingerprint(login.model_dump()),
            engine=pin,
        )
        proof = pinned(draft, sha) if draft else None
        if proof is not None and (
            proof["format"] != "form-draft/1"
            or proof["binding"] != base
            or not proof["layout"]
            or len(proof["names"]) != len(spec.samples)
            or len(set(proof["names"])) != len(proof["names"])
            or spec.identity in proof["names"]
        ):
            raise ValueError
        request = dict(
            **base,
            format="form-receipt/1",
            mode="execute" if proof else "preview",
            draft=sha,
            output=fingerprint(str(out)),
        )
        digest = fingerprint(request)
        if not approve:
            echo(
                dict(
                    approval=digest,
                    scope=spec.model_dump(),
                    fields=proof["names"] if proof else None,
                    effects=["create", "update", "delete"] if proof else ["intercept locally only"],
                    limits="180 requests, 480s + 90s for cleanup. Only exact searches.",
                )
            )
            return
        if approve != digest:
            raise ValueError
        creds = secrets_for(login.site, "", "")
        if not creds:
            raise ValueError
        out.mkdir(mode=0o700)
        row: dict[str, Any] = dict(
            **request,
            approval=digest,
            scope="UI_AND_SEARCH",
            started=datetime.now(UTC).isoformat(),
            stage="login",
            requests=0,
            stop="interrupted",
            cleanup="NOT_NEEDED",
            sent=[],
            acknowledged=[],
            checks=[],
            statuses={},
            incidents=[],
            baseline_absent=False,
            recovery=False,
        )

        def save() -> None:
            replace_file(out / "checkpoint.json", json.dumps(row, allow_nan=False))

        def journal(marker: str, reference: str) -> None:
            write(out / "recovery.json", dict(approval=digest, marker=marker, reference=reference))

        save()
        try:
            binding = asyncio.run(
                driver.run(spec, login, creds, exe, row, save, journal, fingerprint, proof)
            )
            if not proof:
                path = out / "draft.json"
                write(path, dict(format="form-draft/1", binding=base, **binding))
                row["draft_sha"] = hashlib.sha256(path.read_bytes()).hexdigest()
            row["stop"] = ""
        except Stop as exc:
            row["stop"] = str(exc)
        except KeyboardInterrupt:
            row["stop"] = "interrupted"
        except Exception as exc:
            row.update(stop="incomplete", exception=type(exc).__name__)
        row.update(finished=datetime.now(UTC).isoformat(), gate=rules.verdict(row))
        save()
        receipt = FileSystemEvidenceStore(out.parent).write_text(
            out.name, "receipt.json", json.dumps(row, allow_nan=False), redact=False
        )
        echo(
            dict(
                **{
                    k: row.get(k)
                    for k in (
                        "stage",
                        "gate",
                        "stop",
                        "fields",
                        "draft_sha",
                        "sent",
                        "cleanup",
                        "recovery",
                    )
                },
                receipt=receipt.sha256,
            )
        )
        if row["gate"] == "BLOCK":
            raise typer.Exit(1)
        if row["stop"] or row["gate"] == "INCONCLUSIVE":
            raise typer.Exit(3)
    except typer.Exit:
        raise
    except ERRORS:
        raise typer.BadParameter(
            "Check form scope, login, approved digest and fresh output folder."
        ) from None
