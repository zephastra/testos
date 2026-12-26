"""Reviewed local compositions of trusted checks, sharing the ordinary one-shot grant."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Literal

from pydantic import Field
from testos_driver_sdk import check_pack as contract
from testos_driver_sdk.check_pack import Check, CheckPack, Data

from . import trace_check
from .local_retest import read, write
from .project_scan import fingerprint, scan

Row = dict[str, Any]
FORMAT = "check-pack/1"
NAME = "testos-checks.json"


class Plan(Data):
    format: Literal["check-pack/1"]
    asset: str = Field(pattern="^[0-9a-f]{64}$")
    operations: list[int] = Field(min_length=1, max_length=8)


def file(root: Path, index: int) -> Path:
    return root / f"observation-{index}.json"


def capability(check: Check) -> trace_check.Limits:
    from .capability_catalog import registry

    spec = registry().spec(check.method)
    if (
        spec.kind != "method"
        or not spec.id.endswith("_trace")
        or spec.version != check.version
        or spec.objective != "trace"
    ):
        raise ValueError("Unsupported pack capability")
    return trace_check.Limits.model_validate(
        dict(
            format="trace-check/1",
            kind=spec.id.removesuffix("_trace"),
            limit=check.limit,
            reference=NAME,
            candidate="sample.json",
        )
    )


def manifest(root: Path) -> CheckPack:
    pack = CheckPack.model_validate(read(root / NAME))
    for check in pack.checks:
        plan = capability(check)
        trace_check.validate_reference(plan, check.reference)
    return pack


def revision(pack: CheckPack) -> str:
    return fingerprint(pack.model_dump())


def inventory(root: Path, pack: CheckPack) -> dict[str, bytes]:
    contents: dict[str, bytes] = {}
    if any(c.sources for c in pack.checks):
        scan(root, inventory=contents)
    return contents


def code_id(check: Check, files: dict[str, bytes]) -> str | None:
    if not check.sources:
        return None
    return fingerprint([(name, hashlib.sha256(files[name]).hexdigest()) for name in check.sources])


def subject(root: Path, index: int, check: Check, files: dict[str, bytes]) -> tuple[Row, Row]:
    sample = read(file(root, index))
    code = code_id(check, files)
    if code:
        if (
            set(sample) != {"revision", "data"}
            or sample["revision"] != code
            or not isinstance(sample["data"], dict)
        ):
            raise ValueError("Regenerate observations against current sources")
        sample = sample["data"]
    return dict(sample=fingerprint(sample), code=code), sample


def catalog(root: Path, history: Row) -> Row:
    if not (root / NAME).exists():
        return {}
    try:
        pack = manifest(root)
        files = inventory(root, pack)
    except (ValueError, KeyError, OSError, TypeError, RecursionError, OverflowError):
        return dict(missing=["check_manifest_invalid"])
    asset = revision(pack)
    options = []
    last: Row = {}
    for run in history.get("runs", []):
        if run.get("pack") == asset:
            last.update(run["checks"])
    for i, c in enumerate(pack.checks, 1):
        row: Row = dict(index=i, method=c.method, required=c.required)
        latest = last.get(str(i))
        try:
            if latest and latest["code"] != code_id(c, files):
                row["source_changed"] = True
            current, _ = subject(root, i, c, files)
            row["observed"] = True
            if latest:
                row.update(
                    prior=latest["gate"],
                    changed=current["sample"] != latest["sample"],
                    source_changed=current["code"] != latest["code"],
                )

        except (ValueError, KeyError, OSError, TypeError, RecursionError, OverflowError):
            row.update(observed=False, refresh_evidence=True)
        options.append(row)
    return dict(asset=asset, checks=options, execution="NOT_RUN")


def scope(root: Path, plan: Plan) -> tuple[Row, dict[int, Row]]:
    pack = manifest(root)
    if revision(pack) != plan.asset or pack.selected(plan.operations) != plan.operations:
        raise ValueError("Selection or pack changed")
    files = inventory(root, pack)
    subjects = {}
    data = {}
    rules = []
    for i in plan.operations:
        check = pack.checks[i - 1]
        subjects[str(i)], data[i] = subject(root, i, check, files)
        lim = capability(check)
        rules.append(
            dict(
                index=i,
                method=check.method,
                limit=check.limit,
                pin=trace_check.method_pin(lim),
                required=check.required,
            )
        )
    criteria = dict(
        root=fingerprint(str(root)),
        plan=plan.model_dump(),
        rules=rules,
        evaluator=[
            hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (__file__, contract.__file__)
        ],
    )
    return dict(format=FORMAT, criteria=criteria, subject=subjects), data


def propose(root: Path, asset: str | None, indexes: list[int] | None) -> tuple[Row, Row]:
    base = dict(objective="pack", execution="NOT_RUN", release="UNDECIDED")
    try:
        pack = manifest(root)
        if asset != revision(pack):
            raise ValueError("Stale catalog")
        selected = pack.selected(indexes or [])
        plan = Plan(format="check-pack/1", asset=asset, operations=selected)
        bound, _ = scope(root, plan)
        return dict(
            base,
            status="DRAFT",
            missing=[],
            scope=fingerprint(dict(bound, parent=None)),
            selected=selected,
            omitted=[i for i in range(1, len(pack.checks) + 1) if i not in selected],
        ), plan.model_dump()
    except (ValueError, KeyError, OSError, TypeError, RecursionError, OverflowError, ImportError):
        return dict(
            base, status="NEEDS_INPUT", missing=["review_pack_selection_runtime_and_evidence"]
        ), {}


def judge(rules: list[Row], rows: list[Row]) -> str:
    outcomes = []
    for rule, row in zip(rules, rows, strict=True):
        lim = capability(
            Check(method=rule["method"], limit=rule["limit"], reference={"bound": True})
        )
        status = trace_check.verdict(lim, row["facts"])
        if row["index"] != rule["index"] or status != row["gate"]:
            raise ValueError("Invalid measurement")
        outcomes.append(status)
    if "BLOCK" in outcomes:
        return "BLOCK"
    return "PASS" if outcomes and set(outcomes) == {"PASS"} else "INCONCLUSIVE"


def verified(folder: Path, pin: str) -> Row:
    binding = read(folder / "approval.json")
    receipt = read(folder / "receipt.json")
    if (
        binding["format"] != FORMAT
        or fingerprint(receipt) != pin
        or receipt["approval"] != fingerprint(binding)
        or receipt["release"] != "UNDECIDED"
        or judge(binding["criteria"]["rules"], receipt["facts"]["pack"]) != receipt["gate"]
    ):
        raise ValueError("Invalid check pack receipt")
    return binding


def perform(
    plan: Path, folder: Path, approve: str | None, previous: Path | None, previous_sha: str | None
) -> Row:
    if (
        plan.resolve(strict=True) != plan
        or folder.resolve() != folder
        or bool(previous) != bool(previous_sha)
    ):
        raise ValueError("Invalid pack scope")
    selected = Plan.model_validate(read(plan))
    binding, samples = scope(plan.parent, selected)
    binding["parent"] = previous_sha
    criteria = binding["criteria"]
    if previous and previous_sha and verified(previous, previous_sha)["criteria"] != criteria:
        raise ValueError("Check pack rules changed")
    digest = fingerprint(binding)
    pack = manifest(plan.parent)
    if revision(pack) != selected.asset:
        raise ValueError("Changed manifest")
    if approve is None:
        return dict(
            status="PREVIEW",
            digest=digest,
            **binding,
            order=[r["method"] for r in criteria["rules"]],
            review=pack.model_dump(),
        )
    if approve != digest:
        raise ValueError("Scope changed")
    folder.mkdir(mode=0o700)
    write(folder / "approval.json", binding)
    rows = []
    for i, sample in samples.items():
        check = pack.checks[i - 1]
        lim = capability(check)
        try:
            facts = trace_check.observe(lim, check.reference, sample)
        except (ValueError, TypeError, KeyError, OverflowError, RuntimeError):
            facts = {"complete": False}
        rows.append(dict(index=i, gate=trace_check.verdict(lim, facts), facts=facts))
    result = dict(
        approval=digest,
        gate=judge(criteria["rules"], rows),
        release="UNDECIDED",
        facts=dict(pack=rows),
    )
    write(folder / "receipt.json", result)
    return dict(digest=fingerprint(result), **result)
