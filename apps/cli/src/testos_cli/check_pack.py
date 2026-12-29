"""Reviewed local compositions of trusted checks, sharing the ordinary one-shot grant."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field
from testos_driver_sdk import check_pack as contract
from testos_driver_sdk.check_pack import Check, CheckPack, Data

from . import trace_check
from .local_retest import read, write
from .project_scan import fingerprint, scan

if TYPE_CHECKING:
    from .local_plan import Discovery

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


class Inventory(dict[str, bytes]):
    """A single scan snapshot. Never reuse its graph across scans or approvals."""

    graph: tuple[dict[str, list[str]], set[str]] | None = None
    truncated = False


def inventory(root: Path, pack: CheckPack) -> dict[str, bytes]:
    contents = Inventory()
    if any(c.sources for c in pack.checks):
        contents.truncated = bool(scan(root, inventory=contents)["truncated"])
    return contents


def dependencies_for(check: Check, files: dict[str, bytes]) -> tuple[list[str], bool]:
    """Keep explicit roots; trace statically resolved local imports without executing them."""
    if not check.sources:
        return [], False
    from .project_impact import WEB, dependencies

    if any(src not in files for src in check.sources):
        raise ValueError("Missing declared source")
    if isinstance(files, Inventory):
        if files.truncated:
            raise ValueError("Incomplete dependency scan")
        if files.graph is None:
            files.graph = dependencies(files)
        edges, uncertain = files.graph
    else:
        edges, uncertain = dependencies(files)
    seen: set[str] = set()
    stack = list(check.sources)
    while stack:
        path = stack.pop()
        if path not in seen:
            seen.add(path)
            stack.extend(edges.get(path, []))
    fallback = bool(uncertain & seen) or any(not p.endswith((".py", *WEB)) for p in seen)
    if fallback:
        seen.update(files)
    return [*check.sources, *sorted(seen.difference(check.sources))], fallback


def code_id(check: Check, files: dict[str, bytes]) -> str | None:
    paths, _ = dependencies_for(check, files)
    if not paths:
        return None
    return fingerprint([(name, hashlib.sha256(files[name]).hexdigest()) for name in paths])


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


def track(history: Row, asset: str, index: int) -> Row:
    """Verified per-check history, including runs with a different subset of the same pack."""
    counts = {"PASS": 0, "BLOCK": 0, "INCONCLUSIVE": 0}
    failure = None
    passed = None
    reopened = 0
    previous = None
    lineage = []
    for run in history.get("runs", []):
        if run.get("pack") != asset or str(index) not in run["checks"]:
            continue
        outcome = run["checks"][str(index)]["gate"]
        counts[outcome] += 1
        if outcome == "BLOCK":
            if previous == "PASS" and failure is not None:
                reopened += 1
            failure = run["receipt"]
            lineage.append(failure)
        if outcome == "PASS":
            passed = run["receipt"]
        if outcome != "INCONCLUSIVE":
            previous = outcome
    assets = {a["failure"]: a for a in history.get("regressions", [])}
    repairs = [assets[receipt] for receipt in lineage if receipt in assets]
    result: Row = dict(counts=counts, last_failure=failure, last_pass=passed, recurrences=reopened)
    if repairs:
        result["repairs"] = len(repairs)
        result["last_repair"] = {k: repairs[-1][k] for k in ("id", "failure", "verified_retest")}
    return result


def related_failures(history: Row, asset: str, key: str) -> list[Row]:
    """Only exact, unambiguous matches. Never carry over a verdict or an approval."""
    found = []
    repairs = {item["failure"]: item["verified_retest"] for item in history.get("regressions", [])}
    for run in reversed(history.get("runs", [])):
        if run.get("pack") == asset or not run.get("pack"):
            continue
        for old, item in run["checks"].items():
            if item.get("anchor") == key and item["gate"] == "BLOCK":
                found.append(
                    dict(
                        previous_index=int(old),
                        failure=run["receipt"],
                        verified_retest=repairs.get(run["receipt"]),
                    )
                )
                if len(found) == 3:
                    return found
    return found


def catalog(root: Path, history: Row, capture: Discovery | None = None) -> Row:
    if not (root / NAME).exists():
        return {}
    try:
        pack = manifest(root)
        if capture is None:
            files = inventory(root, pack)
        else:
            snapshot = Inventory(capture.files)
            snapshot.truncated = capture.truncated
            files = snapshot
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
        row["memory"] = track(history, asset, i)
        if pack.checks.count(c) == 1:
            related = related_failures(history, asset, fingerprint(c.model_dump()))
            if related:
                row["memory"]["related_failures"] = related
        if latest:
            row["prior"] = latest["gate"]
        try:
            if c.sources:
                closure, fallback = dependencies_for(c, files)
                row.update(dependency_count=len(closure), conservative=fallback)
            if latest and latest["code"] != code_id(c, files):
                row["source_changed"] = True
            current, sample = subject(root, i, c, files)
            trace_check.validate_sample(capability(c), sample)
            row["observed"] = True
            if latest:
                row.update(
                    prior=latest["gate"],
                    changed=current["sample"] != latest["sample"],
                    source_changed=current["code"] != latest["code"],
                )

        except (ValueError, KeyError, OSError, TypeError, RecursionError, OverflowError):
            row.update(observed=False, refresh_evidence=True)
            if c.sources and latest and "dependency_count" not in row:
                row["dependency_unknown"] = True
        row["reasons"] = [
            reason
            for flag, reason in (
                (c.required, "required"),
                (row["memory"].get("related_failures") and not latest, "prior_rule_failure"),
                (latest is None, "unverified"),
                (row.get("changed"), "new_observation"),
                (row.get("source_changed"), "source_change"),
                (row.get("prior") in ("BLOCK", "INCONCLUSIVE"), "prior_unresolved"),
                (row["memory"]["recurrences"], "recurring_failure"),
            )
            if flag
        ]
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
                **trace_check.evidence_requirements(lim.kind, check.reference),
                **(
                    dict(total_permitted=check.reference["max_slow_windows"])
                    if check.method == "sustained_trace"
                    and check.reference.get("max_slow_windows") is not None
                    else {}
                ),
                **(
                    dict(anchor=fingerprint(check.model_dump()))
                    if pack.checks.count(check) == 1
                    else {}
                ),
                **(
                    dict(require_sequence=True, edges=check.reference.get("precedence", []))
                    if check.method == "delivery_trace"
                    and (
                        check.reference.get("sequential") is True
                        or check.reference.get("precedence")
                    )
                    else {}
                ),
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
        if (
            rule.get("require_sequence")
            and row["facts"].get("complete") is True
            and (
                "sequence" not in row["facts"]
                or row["facts"]["sequence"].get("edges", []) != rule.get("edges", [])
            )
        ):
            raise ValueError("Missing sequential observations")
        if (
            "total_permitted" in rule
            and row["facts"].get("complete") is True
            and row["facts"].get("total_permitted") != rule["total_permitted"]
        ):
            raise ValueError("Changed cumulative budget")
        status = trace_check.verdict(lim, row["facts"], rule)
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
    rows: list[Row] = []
    for i, sample in samples.items():
        check = pack.checks[i - 1]
        lim = capability(check)
        try:
            facts = trace_check.observe(lim, check.reference, sample)
        except (ValueError, TypeError, KeyError, OverflowError, RuntimeError):
            facts = {"complete": False}
        rule = criteria["rules"][len(rows)]
        rows.append(dict(index=i, gate=trace_check.verdict(lim, facts, rule), facts=facts))
    result = dict(
        approval=digest,
        gate=judge(criteria["rules"], rows),
        release="UNDECIDED",
        facts=dict(pack=rows),
    )
    write(folder / "receipt.json", result)
    return dict(digest=fingerprint(result), **result)
