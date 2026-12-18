"""Bounded property and mutation checks for a single integer threshold predicate.
Never import or execute a candidate module.
"""

import ast
import operator
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Int = Annotated[int, Field(strict=True, ge=-(10**15), le=10**15)]
OPS: dict[str, Callable[[int, int], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    criterion: str = Field(min_length=1, max_length=500)
    function: str = Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$")
    comparison: Literal[">", ">=", "<", "<=", "==", "!="]
    threshold: Int
    examples: list[Int] = Field(min_length=1, max_length=1000)


def predicate(source: str, name: str) -> tuple[str, int]:
    functions = [
        s for s in ast.parse(source).body if isinstance(s, ast.FunctionDef) and s.name == name
    ]
    if len(functions) != 1:
        raise ValueError("Expected one top-level predicate")
    return predicate_node(functions[0])


def predicate_node(fn: ast.FunctionDef) -> tuple[str, int]:
    """Use after checking that the definition is unique in its module."""
    args = fn.args
    if (
        fn.decorator_list
        or len(args.args) != 1
        or args.posonlyargs
        or args.vararg
        or args.kwarg
        or args.kwonlyargs
        or args.defaults
        or len(fn.body) != 1
        or not isinstance(fn.body[0], ast.Return)
    ):
        raise ValueError("Only a plain one-argument return statement is supported")
    expr = fn.body[0].value
    if (
        not isinstance(expr, ast.Compare)
        or len(expr.ops) != 1
        or not isinstance(expr.left, ast.Name)
        or expr.left.id != args.args[0].arg
    ):
        raise ValueError("Expected return value <op> integer")
    name_map = {
        ast.Gt: ">",
        ast.GtE: ">=",
        ast.Lt: "<",
        ast.LtE: "<=",
        ast.Eq: "==",
        ast.NotEq: "!=",
    }
    symbol = name_map.get(type(expr.ops[0]))
    number = ast.literal_eval(expr.comparators[0])
    if symbol is None or type(number) is not int or abs(number) > 10**15:
        raise ValueError("Unsupported threshold")
    return symbol, number


def strength(source: str, rule: Contract) -> dict[str, Any]:
    op, bound = predicate(source, rule.function)

    def expected(n: int) -> bool:
        return OPS[rule.comparison](n, rule.threshold)

    # Predicates are constant between adjacent thresholds on the integer domain.
    probes = sorted(
        set(rule.examples) | {b + d for b in (bound, rule.threshold) for d in (-1, 0, 1)}
    )
    failures = [
        {"input": n, "expected": expected(n), "actual": OPS[op](n, bound)}
        for n in probes
        if expected(n) != OPS[op](n, bound)
    ]
    mutants = []
    if not failures:
        for symbol in OPS:
            if symbol == op:
                continue
            killed = any(OPS[symbol](n, bound) != expected(n) for n in rule.examples)
            witness = next(n for n in probes if OPS[symbol](n, bound) != expected(n))
            mutants.append({"operator": symbol, "killed": killed, "counterexample": witness})
    return {
        "criterion": rule.criterion,
        "function": rule.function,
        "inputs": probes,
        "counterexamples": failures,
        "mutants": mutants,
        "gate": "BLOCK"
        if failures
        else "PASS"
        if all(m["killed"] for m in mutants)
        else "INCONCLUSIVE",
    }
