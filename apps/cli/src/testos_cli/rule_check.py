"""Compile a coding assistant's local, untrusted proposal into a pinned check.

The assistant interprets the requirement. The operator verifies the exact citation
and examples. No project text, input values or routes are returned over MCP.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field
from testos_kernel import example_logic, mutation

from . import example_plan, local_api, local_plan, monitors
from .local_retest import read
from .project_scan import DOC, PRIVATE, fingerprint, scan
from .state_check import ERRORS, Strict

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]
DRAFT = "testos-rule.json"


class Cases(Strict):
    kind: Literal["cases"]
    source: str
    function: str
    samples: list[Row] = Field(min_length=1, max_length=32)


class Count(Strict):
    kind: Literal["count"]
    path: str
    field: str = Field(pattern=r"^[A-Za-z_]\w{0,47}$")


class Draft(Strict):
    document: str
    line: int = Field(ge=1)
    check: Cases | Count = Field(discriminator="kind")


class Rule(Draft):
    quote: str
    origin: str = ""


def guide(root: Path) -> Row:
    return dict(
        draft_present=(root / DRAFT).is_file(),
        proposal=dict(objective="contract"),
        instruction=(
            "Use only a user-approved public requirement you can read locally. "
            "Interpret its meaning yourself. Ask about ambiguity. Never derive expected "
            "results from the candidate. Propose synthetic cases in project-root "
            "testos-rule.json using document (relative .md/.txt/.rst), line (1-based) "
            "and check. Do not overwrite an existing draft without permission. "
            "One rule per plan. Call propose_test_plan with objective contract. "
            "A human must independently verify the citation and outcomes before execution."
        ),
        check_formats=[
            "kind=cases, source (project relative), function, samples (1..32 objects with "
            "args array and expected JSON value, optional range [argumentIndex,low,high]). "
            "Bounded expressions only. Python strings, integers, bool, null, lists and objects. "
            "JavaScript and TypeScript integer inputs only.",
            "kind=count, path (observed public GET), field (top-level integer). "
            "Requires a locally bound API and reviewed MongoDB collection count.",
        ],
    )


def citation(files: dict[str, bytes], doc: str, line: int) -> str:
    if doc not in files or Path(doc).suffix.lower() not in DOC:
        raise ValueError("Missing requirement document")
    lines = files[doc].decode("utf-8-sig").splitlines()
    quote = lines[line - 1].strip() if 1 <= line <= len(lines) else ""
    if not 3 <= len(quote) <= 280 or not quote.isprintable() or PRIVATE.search(quote):
        raise ValueError("One public requirement line is required")
    return quote


def bind(root: Path, rule: Rule) -> tuple[Row, Row, Any]:
    files: dict[str, bytes] = {}
    scan(root, inventory=files)
    if citation(files, rule.document, rule.line) != rule.quote:
        raise ValueError("Requirement changed. Review a new plan.")
    engines = [__file__, example_plan.__file__, example_logic.__file__, mutation.__file__]
    pin: Row = dict(
        runtime=sys.version,
        document=hashlib.sha256(files[rule.document]).hexdigest(),
        engine=fingerprint([hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in engines]),
    )
    check = rule.check
    if isinstance(check, Cases):
        if rule.origin:
            raise ValueError("Examples cannot approve a service")
        for target, expr in example_logic.inventory(files, PRIVATE):
            if target["source"] == check.source and target["function"] == check.function:
                samples = example_logic.cases(json.dumps(check.samples), target, PRIVATE)
                pin.update(target=target, samples=fingerprint(samples))
                subject = dict(
                    source_sha=hashlib.sha256(files[check.source]).hexdigest(),
                    line=getattr(expr, "lineno", None),
                )
                return pin, subject, (expr, target, samples)
        raise ValueError("No matching bounded expression")
    contracts = local_plan.prepare(root, rule.origin)["contracts"]
    if len(contracts) != 1:
        raise ValueError("Choose one OpenAPI document")
    step = next((s for s in contracts[0]["steps"] if s["path"] == check.path), None)
    if not step or step["fields"].get(check.field) != "integer":
        raise ValueError("Choose a required integer field on an observed GET")
    api = local_api.ApiPlan.model_validate(dict(origin=rule.origin, steps=[step]))
    pin.update(
        api=local_api.binding(root, api),
        monitor=monitors.bind(root, "mongodb"),
        api_engine=hashlib.sha256(Path(local_api.__file__).read_bytes()).hexdigest(),
    )
    return pin, {}, api


def propose(link: Connection) -> tuple[Row, Row]:
    root = link.bound_project()
    reply = dict(objective="contract", execution="NOT_RUN", release="UNDECIDED")
    missing = "public_rule_draft"
    try:
        content = read(root / DRAFT)
        encoded = json.dumps(content, ensure_ascii=False)
        if len(encoded) > 16384 or PRIVATE.search(encoded):
            raise ValueError("Use only small synthetic public cases")
        draft = Draft.model_validate(content)
        missing = "independent_requirement_line"
        files: dict[str, bytes] = {}
        scan(root, inventory=files)
        quote = citation(files, draft.document, draft.line)
        origin = ""
        if isinstance(draft.check, Count):
            missing = "loopback_origin"
            entry = read(link.root / "target.json")
            if entry["connection"] != link.pin:
                raise ValueError("Different connection")
            origin = entry["origin"]
            missing = "observed_integer_get_and_mongodb_profile"
        else:
            missing = "compatible_target_and_unique_public_cases"
        rule = Rule(**draft.model_dump(), quote=quote, origin=origin)
        pin, subject, _ = bind(root, rule)
    except (*ERRORS, ImportError):
        return dict(
            reply,
            status="NEEDS_INPUT",
            missing=[missing],
            next_step="Check inspect_project.guide.contract and the cited local source.",
        ), {}
    plan = dict(format="agent-plan/9", contract=rule.model_dump())
    return dict(
        reply,
        status="DRAFT",
        method=rule.check.kind,
        scope=fingerprint([plan, pin, subject]),
        next_step="Review the independent requirement, public examples and target locally.",
    ), plan


def run(root: Path, rule: Rule, pin: Row, runtime: Any) -> Row:
    if isinstance(rule.check, Cases):
        return example_plan.run(runtime)
    config = monitors.configured(root, "mongodb")
    if (
        not isinstance(config, monitors.MongoProfile)
        or fingerprint(config.model_dump()) != pin["monitor"]["profile"]
    ):
        raise ValueError("Changed count expectation")
    field = rule.check.field
    values: list[int] = []

    def capture(_: int, obj: Row) -> None:
        values.append(obj[field])

    result = local_api.check(runtime, observe=capture)
    result["kind"] = "count"
    result["failures"] = []
    if result["gate"] != "PASS" or len(values) != 1:
        if result["gate"] == "PASS":
            result["gate"] = "INCONCLUSIVE"
        result["failures"].append(
            "api_contract" if result["gate"] == "BLOCK" else "api_unavailable"
        )
        result["database"] = "NOT_RUN"
        return result
    observed = monitors.run(root, "mongodb", pin["monitor"])
    result.update(api_count=values[0], database=observed, expected=config.expected_count)
    if observed["gate"] == "INCONCLUSIVE":
        result.update(gate="INCONCLUSIVE", failures=["database_unavailable"])
        return result
    count = observed["observations"]["count"]
    if values[0] != config.expected_count:
        result["failures"].append("api_count")
    if observed["gate"] != "PASS":
        result["failures"].append("database_count")
    if observed["observations"]["capped"] or count != values[0]:
        result["failures"].append(
            "count_capped" if observed["observations"]["capped"] else "disagreement"
        )
    result["gate"] = "BLOCK" if result["failures"] else "PASS"
    return result


def summary(data: Row) -> Row:
    if data.get("kind") == "count":
        return dict(
            scope="sequential_api_mongodb_count",
            failures=data["failures"],
            database=data["database"]
            if isinstance(data["database"], str)
            else data["database"]["gate"],
        )
    result = example_plan.summary(data)
    result["scope"] = "cited_expression_examples"
    return result
