"""Infer sequence/iterator equivalence from paired Python assertions."""

import ast
import re
from collections import Counter
from typing import Any

Record = dict[str, Any]


def unwrap(expr: ast.expr, name: str) -> ast.expr | None:
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == name
        and len(expr.args) == 1
        and not expr.keywords
    ):
        return expr.args[0]
    return None


def sequence(node: ast.expr) -> str:
    value = ast.literal_eval(node)
    if (
        not isinstance(value, (str, list, tuple))
        or len(value) > 64
        or any(type(v) not in (str, int, bool, type(None)) for v in value)
    ):
        raise ValueError
    return repr(value)


def collect(tree: ast.Module, path: str, private: re.Pattern[str]) -> list[Record]:
    imports = {
        a.asname or a.name: (stmt.module, a.name)
        for stmt in tree.body
        if isinstance(stmt, ast.ImportFrom) and stmt.module and not stmt.level
        for a in stmt.names
        if not a.name.startswith("_")
    }
    bindings: Counter[str] = Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.alias):
            bindings[node.asname or node.name.split(".")[0]] += 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings[node.id] += 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings[node.name] += 1
        elif isinstance(node, ast.arg):
            bindings[node.arg] += 1
    if any(bindings[k] for k in ("list", "iter", "*")):
        return []
    result = []
    for test in tree.body:
        if not isinstance(test, ast.FunctionDef) or not test.name.startswith("test"):
            continue
        groups: dict[tuple[str, int, str], dict[bool, list[tuple[str, int]]]] = {}
        for stmt in test.body:
            if not isinstance(stmt, ast.Assert) or not isinstance(stmt.test, ast.Compare):
                continue
            cmp = stmt.test
            if len(cmp.ops) != 1 or not isinstance(cmp.ops[0], ast.Eq):
                continue
            call = unwrap(cmp.left, "list")
            if (
                not isinstance(call, ast.Call)
                or not isinstance(call.func, ast.Name)
                or call.keywords
                or len(call.args) != 2
            ):
                continue
            name = call.func.id
            n, items = call.args
            if (
                name not in imports
                or bindings[name] != 1
                or not isinstance(n, ast.Constant)
                or type(n.value) is not int
                or not 0 <= n.value <= 1024
            ):
                continue
            inner = unwrap(items, "iter")
            rhs = cmp.comparators[0]
            try:
                arg = sequence(inner or items)
                if not ast.literal_eval(arg):
                    continue
                wrapped = unwrap(rhs, "list")
                if wrapped is None and not isinstance(rhs, ast.List):
                    continue
                answer = repr(list(ast.literal_eval(sequence(wrapped or rhs))))
            except (ValueError, TypeError, RecursionError, SyntaxError):
                continue
            if len(arg) + len(answer) > 280 or private.search(arg + answer):
                continue
            groups.setdefault((name, n.value, arg), {}).setdefault(inner is not None, []).append(
                (answer, stmt.lineno)
            )
        for (name, count, arg), sides in groups.items():
            if (
                len(sides) != 2
                or any(len(v) != 1 for v in sides.values())
                or sides[True][0][0] != sides[False][0][0]
            ):
                continue
            module, fn = imports[name]
            result.append(
                dict(
                    module=module,
                    function=fn,
                    test_source=path,
                    test_lines=[sides[b][0][1] for b in (False, True)],
                    anchor=count,
                    anchor_expected=sides[False][0][0],
                    items=arg,
                )
            )
    return result


def expand(
    pairs: list[Record], definitions: dict[tuple[str, str], list[tuple[str, int]]]
) -> list[Record]:
    cases = []
    seen = {(p["module"], p["function"], p["items"], p["anchor"]) for p in pairs}
    for pair in pairs:
        key = pair["module"], pair["function"]
        sources = definitions.get(key, [])
        if len(sources) != 1:
            continue
        source, line = sources[0]
        arg = pair["items"]
        length = len(ast.literal_eval(arg))
        for n in sorted({0, 1, length - 1, length, length + 1}):
            index = (*key, arg, n)
            if index in seen:
                continue
            seen.add(index)
            cases.append(
                dict(
                    **pair,
                    source=source,
                    line=line,
                    args=[str(n), arg],
                    wrap="list",
                    expected="序列与迭代器输出一致（推断）",
                    basis="sequence-equivalence",
                )
            )
            if len(cases) >= 151:
                return cases
    return cases
