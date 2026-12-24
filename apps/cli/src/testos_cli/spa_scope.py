"""Offline owner review of a single synthetic sign-in and page recording."""

import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import typer
from pydantic import Field
from testos_contracts.form import Name, Route
from testos_contracts.form_shape import PublicSpec
from testos_contracts.spa import Digest

from .local_retest import read, write
from .project_scan import fingerprint
from .spa_connection import Connection, Reference
from .spa_flow import leaves
from .spa_start import Grant
from .spa_storage import Row


class Owner(PublicSpec):
    """Write, identity, table and baseline permissions cannot originate from browser traffic."""

    role: Name
    assets: Route
    auth: Literal["basic", "bearer"]
    option: tuple[Name, Name] | None = None
    refresh: Route | None = None
    endpoint: Route
    method: Literal["PUT", "PATCH"]
    status: int = Field(ge=200, le=299)
    tables: list[Name]
    journals: dict[Name, Name] = Field(default_factory=dict)
    revision: Digest
    preserved: Digest
    session: Reference = "env:TESTOS_TRIAL_SESSION"
    database: Reference = "env:TESTOS_TRIAL_DB"


def derive(owner: Owner, target: str, recording: Row) -> Row:
    parsed = urlsplit(target)
    origin = "http://" + parsed.netloc
    page = parsed.path
    if target != origin + page or owner.assets.endswith("/") or not page:
        raise ValueError("Use a single reviewed local edit URL")
    connection = Connection(
        target=origin,
        policy="policy.json",
        session=owner.session,
        database=owner.database,
        recovery="external",
    )
    entries = recording["log"]["entries"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 2000:
        raise ValueError("Need a bounded recording")
    documents: list[str] = []
    login: list[str] = []
    reads: set[str] = set()
    suppressed: set[str] = set()
    refresh_seen = False
    for entry in entries:
        req = entry["request"]
        if set(entry) - {"request", "_resourceType"} or set(req) != {"method", "url"}:
            raise ValueError("Provide stripped request metadata only")
        method, url = req["method"], req["url"]
        if not url.startswith(origin + "/") or not url.isascii() or not url.isprintable():
            raise ValueError("Unexpected origin")
        path = url[len(origin) :]
        if any(c in path for c in ("?", "#", "%", "\\", "..", "//")):
            raise ValueError("Use path metadata only")
        if entry.get("_resourceType") == "document":
            if method != "GET" or len(documents) >= 2:
                raise ValueError("Record only the sign-in and one page")
            documents.append(path)
        elif not documents:
            raise ValueError("Begin at sign-in")
        elif method == "GET":
            if not path.startswith(owner.assets + "/"):
                reads.add(path)
        elif method == "POST" and path == owner.refresh:
            refresh_seen = True
        elif method == "POST" and len(documents) == 1:
            login.append(path)
        elif method in ("POST", "PATCH", "PUT") and len(documents) == 2 and path != owner.endpoint:
            # Background effects are blocked. No write permission comes from this list.
            suppressed.add(path)
        else:
            raise ValueError("Unexpected effect")
    if (
        len(documents) != 2
        or documents[1] != page
        or documents[0] == page
        or len(login) != 1
        or (owner.refresh is not None and not refresh_seen)
        or reads.intersection(suppressed)
        or reads.intersection(login)
        or owner.refresh in reads
        or set(documents).intersection(reads)
        or owner.endpoint not in reads
    ):
        raise ValueError("Missing or ambiguous access")
    grant = Grant.model_validate_json(
        json.dumps(
            dict(
                owner.model_dump(mode="json", exclude={"session", "database"}),
                connection=connection.model_dump(mode="json"),
                page=page,
                sign_in=documents[0],
                login_path=next(iter(login)),
                reads=sorted(reads),
                suppress=sorted(suppressed),
            )
        )
    )
    data = grant.model_dump(mode="json")
    counts = dict(
        expanded=len(leaves(data)),
        observed_routes=len(reads) + len(suppressed) + 2,
        read_paths=len(reads),
        blocked_effects=len(suppressed),
    )
    return dict(grant=data, event_order=list(grant.journals), counts=counts)


def spa_scope(
    owner: Path, recording: Path, target: str, output: Path, approve: str | None = None
) -> None:
    """Draft a scope from sanitized route metadata. No network, database or model access."""
    try:
        raw = read(owner.absolute())
        basis = Owner.model_validate_json(json.dumps(raw))
        result = derive(basis, target, read(recording.absolute()))
        result["counts"]["owner_values"] = len(leaves(raw))
        digest = fingerprint(["spa-scope/1", result])
        if approve is None:
            result.update(status="REVIEW", digest=digest, requests=0)
        elif approve == digest:
            write(output.absolute(), result["grant"])
            result = dict(status="EXPORTED", digest=digest, counts=result["counts"], requests=0)
        else:
            raise ValueError("Changed grant")
    except (OSError, KeyError, TypeError, AttributeError, RecursionError, ValueError) as exc:
        raise typer.BadParameter("Review the owner scope, stripped recording and digest") from exc
    typer.echo(json.dumps(result))
