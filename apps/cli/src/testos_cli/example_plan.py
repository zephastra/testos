"""Generate bounded public probes for independently reviewed expression checks."""

import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Literal

import typer
from pydantic import Field
from testos_kernel import example_logic, mutation

from .project_scan import PRIVATE, fingerprint, scan
from .state_check import Strict

Row = dict[str, Any]


class Sample(Strict):
    args: list[int] = Field(min_length=1, max_length=6)
    expected: int | bool


class Examples(Strict):
    source: str = Field(min_length=1, max_length=500)
    function: str = Field(min_length=1, max_length=128)
    params: list[str] = Field(min_length=1, max_length=6)
    language: Literal["Python", "JavaScript", "TypeScript"]
    basis: str = Field(min_length=3, max_length=240)
    samples: list[Sample] = Field(min_length=1, max_length=32)


def probes(target: Row, expr: ast.expr) -> list[list[int]]:
    """Try comparison boundaries, then vary one argument at a time."""
    names = target["params"]
    base = [0] * len(names)
    result = []
    for node in ast.walk(expr):
        if isinstance(node, ast.Compare):
            left, right = node.left, node.comparators[0]
            if not isinstance(left, ast.Name):
                left, right = right, left
            if isinstance(left, ast.Name) and left.id in names:
                try:
                    bound = ast.literal_eval(right)
                except (ValueError, TypeError):
                    continue
                if type(bound) is int and abs(bound) < example_logic.LIMIT:
                    for value in (bound - 1, bound, bound + 1):
                        row = base.copy()
                        row[names.index(left.id)] = value
                        if row not in result:
                            result.append(row)
    for i in range(len(names)):
        for value in (-1, 0, 1):
            row = base.copy()
            row[i] = value
            if row not in result:
                result.append(row)
    return result[:12]


def inventory(root: Path, files: dict[str, bytes] | None = None) -> list[tuple[Row, ast.expr, str]]:
    if files is None:
        files = {}
        scan(root, inventory=files)
    return [
        (target, expr, hashlib.sha256(files[target["source"]]).hexdigest())
        for target, expr in example_logic.inventory(files, PRIVATE)
        if not PRIVATE.search(target["source"]) and target["source"].isprintable()
    ]


def options(root: Path, files: dict[str, bytes] | None = None) -> list[Row]:
    return [
        dict(
            target=i,
            language=t["language"],
            arguments=len(t["params"]),
            probes=len(probes(t, e)),
            comparisons=sum(isinstance(n, ast.Compare) for n in ast.walk(e)),
            revision=fingerprint([t, sha]),
        )
        for i, (t, e, sha) in enumerate(inventory(root, files), 1)
    ]


def propose(root: Path, index: int | None) -> tuple[Row, Row]:
    items = options(root)
    if index is not None and (type(index) is not int or not 1 <= index <= len(items)):
        raise ValueError("Choose an observed target")
    chosen = items[index - 1] if index else items[0] if len(items) == 1 else None
    return dict(
        objective="examples",
        status="NEEDS_INPUT",
        choices=items,
        selected=chosen,
        missing=["independent_examples"]
        if chosen
        else ["select_target" if items else "supported_expression"],
        execution="NOT_RUN",
        release="UNDECIDED",
        next_step=(
            "Ask the operator to review generated inputs and supply independent expected results."
            if chosen
            else "Select an observed target or ask for the public contract."
        ),
    ), {}


def complete(root: Path, reply: Row) -> Row:
    chosen = reply["selected"]
    if not chosen:
        raise ValueError("Select a target first")
    available = inventory(root)
    if chosen["target"] > len(available):
        raise ValueError("Target removed")
    target, expr, sha = available[chosen["target"] - 1]
    if chosen["revision"] != fingerprint([target, sha]):
        raise ValueError("Target changed")
    inputs = probes(target, expr)
    typer.echo(json.dumps(dict(target=target, proposed_inputs=inputs), ensure_ascii=False))
    typer.echo("只解释有限表达式。请按独立需求填写公开合成样本，不得使用真实数据。")
    basis = typer.prompt("预期依据（需求编号或简述）", type=str)
    results = json.loads(
        typer.prompt(
            "按顺序填写整数或布尔预期 JSON 数组，或输入完整的公开 args/expected 样本数组", type=str
        )
    )
    if not isinstance(results, list):
        raise ValueError("Expected an array")
    samples = (
        results
        if results and isinstance(results[0], dict)
        else [dict(args=args, expected=value) for args, value in zip(inputs, results, strict=True)]
    )
    spec = Examples.model_validate(dict(**target, basis=basis, samples=samples))
    bind(root, spec)
    return dict(format="agent-plan/7", examples=spec.model_dump())


def bind(root: Path, spec: Examples) -> tuple[Row, Row, tuple[ast.expr, Row, list[Row]]]:
    target = spec.model_dump(exclude={"basis", "samples"})
    if not spec.basis.strip() or not spec.basis.isprintable() or PRIVATE.search(spec.basis):
        raise ValueError("Supply an independent public requirement reference")
    samples = example_logic.cases(
        json.dumps([s.model_dump() for s in spec.samples]), target, PRIVATE
    )
    for t, e, sha in inventory(root):
        if t == target:
            engine = fingerprint(
                [
                    sys.version,
                    *(
                        hashlib.sha256(Path(p).read_bytes()).hexdigest()
                        for p in (__file__, example_logic.__file__, mutation.__file__)
                    ),
                ]
            )
            return (
                dict(engine=engine, scope="reviewed integer examples on a bounded expression"),
                dict(source_sha=sha, line=getattr(e, "lineno", None)),
                (e, t, samples),
            )
    raise ValueError("Expression or signature unavailable")


def run(runtime: tuple[ast.expr, Row, list[Row]]) -> Row:
    rows, stats = example_logic.evaluate(*runtime)
    results = {r["result"] for r in rows}
    gate = "BLOCK" if "MISMATCH" in results else "PASS" if results == {"MATCH"} else "INCONCLUSIVE"
    return dict(gate=gate, rows=rows, stats=stats)


def summary(data: Row) -> Row:
    failures = []
    for i, row in enumerate(data["rows"], 1):
        if row["result"] == "MATCH":
            continue
        item = dict(
            case=i,
            result=row["result"],
            expected_type=type(row["expected"]).__name__,
            actual_type=type(row["actual"]).__name__ if "actual" in row else "unknown",
        )
        if type(row.get("actual")) is int and type(row["expected"]) is int:
            item["direction"] = "above" if row["actual"] > row["expected"] else "below"
        failures.append(item)
    return dict(
        scope="expression_examples_only",
        cases=len(data["rows"]),
        failures=failures,
        coverage=data["stats"],
    )
