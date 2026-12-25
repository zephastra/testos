"""Bounded mutation of pure integer expressions. No project imports or eval."""

import ast
import operator
from collections.abc import Callable
from typing import Any

Record = dict[str, Any]
OPS: dict[str, Callable[[int, int], int | bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
}
SYMBOLS = {
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
}


def integer(node: ast.expr) -> int | None:
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and type(node.operand.value) is int
    ):
        value = -node.operand.value
    elif isinstance(node, ast.Constant) and type(node.value) is int:
        value = node.value
    else:
        return None
    return value if abs(value) <= 10**15 else None


def expression(fn: ast.FunctionDef) -> tuple[str, int] | None:
    args = fn.args
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    if (
        fn.decorator_list
        or len(args.args) != 1
        or args.posonlyargs
        or args.kwonlyargs
        or args.defaults
        or args.vararg
        or args.kwarg
        or len(body) != 1
        or not isinstance(body[0], ast.Return)
    ):
        return None
    op: type[ast.AST]
    expr = body[0].value
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
        op, right = type(expr.ops[0]), expr.comparators[0]
    elif isinstance(expr, ast.BinOp):
        op, right = type(expr.op), expr.right
    else:
        return None
    value = integer(right)
    if (
        op not in SYMBOLS
        or value is None
        or not isinstance(expr.left, ast.Name)
        or expr.left.id != args.args[0].arg
    ):
        return None
    return SYMBOLS[op], value


def assertions(tree: ast.Module, path: str) -> list[Record]:
    """Only direct imports and simple standalone asserts in parameterless tests."""
    imports = {}
    ambiguous = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module and not stmt.level:
            for alias in stmt.names:
                name = alias.asname or alias.name
                if name == "*":
                    return []
                if name in imports:
                    ambiguous.add(name)
                imports[name] = (stmt.module, alias.name)
        elif isinstance(stmt, ast.Import):
            ambiguous.update(a.asname or a.name.split(".")[0] for a in stmt.names)
        elif isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            ambiguous.add(stmt.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            ambiguous.add(node.id)
    rows = []
    for fn in tree.body:
        if (
            not isinstance(fn, ast.FunctionDef)
            or not fn.name.startswith("test")
            or fn.decorator_list
            or fn.args.args
            or fn.args.posonlyargs
            or fn.args.kwonlyargs
            or fn.args.vararg
            or fn.args.kwarg
        ):
            continue
        if any(not isinstance(s, ast.Assert) for s in fn.body):
            continue
        for s in fn.body:
            if not isinstance(s, ast.Assert):
                continue
            expr = s.test
            expected: int | bool | None = True
            if (
                isinstance(expr, ast.Compare)
                and len(expr.ops) == 1
                and isinstance(expr.ops[0], (ast.Eq, ast.Is))
            ):
                rhs = expr.comparators[0]
                expected = (
                    rhs.value
                    if isinstance(rhs, ast.Constant) and type(rhs.value) is bool
                    else integer(rhs)
                )
                if expected is None or (
                    isinstance(expr.ops[0], ast.Is) and type(expected) is not bool
                ):
                    continue
                expr = expr.left
            elif isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
                expected = False
                expr = expr.operand
            if (
                not isinstance(expr, ast.Call)
                or not isinstance(expr.func, ast.Name)
                or len(expr.args) != 1
                or expr.keywords
            ):
                continue
            name = expr.func.id
            x = integer(expr.args[0])
            if x is None or name not in imports or name in ambiguous:
                continue
            module, func = imports[name]
            rows.append(
                dict(
                    module=module,
                    function=func,
                    input=x,
                    expected=expected,
                    test_source=path,
                    test_line=s.lineno,
                )
            )
    return rows


def check(op: str, k: int, cases: list[Record]) -> Record:
    results = [OPS[op](c["input"], k) for c in cases]
    if any(type(v) is not type(c["expected"]) for v, c in zip(results, cases, strict=True)):
        return {"status": "UNSUPPORTED", "mutants": [], "results": []}
    if any(v != c["expected"] for v, c in zip(results, cases, strict=True)):
        return {"status": "BASELINE_FAILED", "mutants": [], "results": results}
    mutants = []
    for other in ("+", "-", "*") if op in "+-*" else (">", ">=", "<", "<=", "==", "!="):
        if other == op:
            continue
        killed = next(
            (i for i, c in enumerate(cases, 1) if OPS[other](c["input"], k) != c["expected"]), None
        )
        row: Record = dict(replacement=other, detected_by=killed)
        if not killed:
            for x in dict.fromkeys([k, k - 1, k + 1, 0, 1, -1]):
                original, changed = OPS[op](x, k), OPS[other](x, k)
                if original != changed:
                    row.update(probe=x, original=original, changed=changed)
                    break
        mutants.append(row)
    return {"status": "ANALYZED", "mutants": mutants, "results": results}
