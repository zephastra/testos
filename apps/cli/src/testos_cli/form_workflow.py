"""One local project owns the harness. A portable reference never grants execution."""

import re
from pathlib import Path
from typing import Any

from testos_contracts.form import FormSequence

from .form_check import check, digest, read_result
from .local_fixture import Fixture
from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint

Row = dict[str, Any]


def register(root: Path, preview: Row) -> str:
    scope = preview["scope"]
    if (
        preview.get("status") != "PREVIEW"
        or scope["format"] != "local-form/4"
        or preview["original"]
    ):
        raise ValueError("Export only a new sequence preview")
    record = dict(
        project=fingerprint(str(root.resolve())),
        adapter=scope["adapter"],
        revision=preview["adapter_sha"],
        fixture=scope["fixture"],
        plan=scope["plan"],
    )
    folder = home(root) / "form-plans"
    folder.mkdir(exist_ok=True, parents=True)
    if folder.resolve() != folder:
        raise ValueError("Unexpected project store")
    code = fingerprint(record)
    path = folder / (code + ".json")
    try:
        write(path, record)
    except FileExistsError:
        if read(path) != record:
            raise ValueError("Stored plan differs") from None
    return "form:" + code


def opened(root: Path, ref: str) -> Row:
    if not re.fullmatch("form:[a-f0-9]{64}", ref):
        raise ValueError("Invalid local form reference")
    root = root.resolve(strict=True)
    path = home(root) / "form-plans" / (ref[5:] + ".json")
    if path.resolve() != path:
        raise ValueError("Unexpected form plan location")
    saved = read(path)
    if (
        fingerprint(saved) != ref[5:]
        or saved["project"] != fingerprint(str(root))
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}\.py", saved["adapter"])
        or digest(root / saved["adapter"]) != saved["revision"]
        or Fixture(root, saved["fixture"]["id"]).binding != saved["fixture"]
    ):
        raise ValueError("Project, adapter or fixture changed")
    FormSequence.model_validate(saved["plan"])
    return saved


def record_review(result: Row) -> Row:
    """Summarize only record projections. Do not expose application values to agents."""
    scope = result["scope"]
    if scope["plan"].get("version") != 4:
        return {}
    checks = result["result"]["checks"]

    def channel(index: int, phase: str, layer: str) -> str:
        observed = result["evidence"]["steps"]
        if index >= len(observed) or (phase == "after" and not observed[index].get("posts")):
            return "NOT_RUN"
        prefix = f"{index + 1}.{phase}.{layer}_records."
        states = [
            checks.get(prefix + name) for name in ("rows", "keyed_sha", "present", "target_sha")
        ]
        if "BLOCK" in states:
            return "BLOCK"
        return "PASS" if all(v == "PASS" for v in states) else "INCONCLUSIVE"

    return dict(
        record_review=[
            dict(
                **step["record"],
                **{
                    phase: {
                        layer: channel(i, phase, layer) for layer in ("page", "api", "database")
                    }
                    for phase in ("before", "after")
                },
            )
            for i, step in enumerate(scope["steps"])
        ]
    )


def summary(root: Path, rid: str, sha: str) -> Row:
    diff: Row = {}
    result = read_result(root, rid, sha, diff=diff)
    if result["format"] != "local-form/4":
        raise ValueError("Expected a lifecycle result")
    item = result["result"]
    ticket = (
        rid
        + "."
        + fingerprint(
            dict(
                id=rid,
                scope=result["scope"],
                revision=result["adapter_sha"],
                original=result["original"],
            )
        )
    )
    return dict(
        id=rid,
        plan=ticket,
        gate=item["gate"],
        release=item["release"],
        recovery=result["evidence"]["recovery"],
        lifecycle=item["steps"],
        **diff,
        **record_review(result),
        gaps=len(result["evidence"]["gaps"]),
        discrepancies=[k for k, v in item["checks"].items() if v == "BLOCK"],
    )


def measure(root: Path, req: Row) -> Row:
    approved = req.get("approved", "")
    if (
        req.get("url")
        or req.get("quick")
        or (
            req["action"] == "verify_run"
            and not re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", approved)
        )
        or (req["action"] == "verify_preview" and approved != "")
        or req["action"] not in ("verify_run", "verify_preview")
    ):
        raise ValueError("Review the exact isolated sequence")
    saved = opened(root, req["ref"])
    plan = FormSequence.model_validate(saved["plan"])
    item = check(
        root,
        plan,
        root / saved["adapter"],
        saved["fixture"]["id"],
        approved,
        expected_revision=saved["revision"],
        expected_fixture=saved["fixture"],
    )
    if not approved:
        return dict(
            digest=item["approve"],
            scope=item["scope"],
            adapter_sha=item["adapter_sha"],
            version="Chromium " + item["scope"]["browser"]["version"],
            fixture=saved["fixture"]["id"],
        )
    result = summary(root, item["id"], item["sha"])
    if result["plan"] != approved:
        raise ValueError("Form receipt mismatch")
    return dict(kind="form", digest=approved, sha=item["sha"], result=result)
