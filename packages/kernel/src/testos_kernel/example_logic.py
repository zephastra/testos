"""Interpret a bounded expression subset. No project imports, eval, or JS runtime."""

import ast
import json
import re
from collections import Counter
from collections.abc import Iterator
from typing import Any

from .mutation import OPS, SYMBOLS

Row = dict[str, Any]
FLIP = {">": ">=", ">=": ">", "<": "<=", "<=": "<", "==": "!=", "!=": "=="}
LIMIT = 2**53 - 1
IDENT = r"[a-zA-Z_]\w{0,63}"
ATOM = rf"(?:{IDENT}|-?(?:0|[1-9][0-9]{{0,14}}))"
JS = re.compile(
    rf"\s*(?:export\s+)?function\s+({IDENT})\s*\(([^()]{{1,500}})\)"
    rf"\s*(:\s*(?:number|boolean))?\s*\{{\s*return[ \t]+({ATOM})[ \t]*"
    rf"(===|!==|>=|<=|>|<|\+|-|\*)[ \t]*({ATOM})\s*;?\s*\}}\s*;?\s*",
    re.ASCII,
)


def bounded(value: Any, depth: int = 0) -> None:
    if depth > 3:
        raise ValueError
    if value is None or type(value) is bool or type(value) is int and abs(value) <= LIMIT:
        return
    if isinstance(value, str) and len(value) <= 128 and value.isprintable():
        return
    if isinstance(value, (list, dict)) and len(value) <= 32:
        for key in value:
            bounded(key, depth + 1)
            if isinstance(value, dict):
                bounded(value[key], depth + 1)
        return
    raise ValueError


def cases(raw: str, target: Row, private: re.Pattern[str]) -> list[Row]:
    def unique(items: list[tuple[str, Any]]) -> Row:
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError
        return obj

    try:
        if not isinstance(raw, str) or len(raw) > 8192:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=unique)
        if (
            not isinstance(data, list)
            or not data
            or private.search(raw)
            or private.search(json.dumps(data, ensure_ascii=False))
        ):
            raise ValueError
        seen: set[str] = set()
        result = []
        for item in data:
            if not isinstance(item, dict) or set(item) - {"range"} != {"args", "expected"}:
                raise ValueError
            args = item["args"]
            if not isinstance(args, list) or len(args) != len(target["params"]):
                raise ValueError
            bounded(item["expected"])
            for arg in args:
                bounded(arg)
            if target["language"] != "Python" and not all(type(v) is int for v in args):
                raise ValueError
            values = [args]
            if "range" in item:
                spec = item["range"]
                if (
                    not isinstance(spec, list)
                    or len(spec) != 3
                    or any(type(i) is not int for i in spec)
                ):
                    raise ValueError
                slot, lo, hi = spec
                if (
                    not 0 <= slot < len(args)
                    or type(args[slot]) is not int
                    or not -LIMIT <= lo <= hi <= LIMIT
                    or hi - lo >= 32
                ):
                    raise ValueError
                values = [args[:slot] + [i] + args[slot + 1 :] for i in range(lo, hi + 1)]
            for row in values:
                key = json.dumps(row, sort_keys=True)
                if key in seen or len(seen) >= 32:
                    raise ValueError
                seen.add(key)
                result.append(dict(args=row, expected=item["expected"]))
        return result
    except (TypeError, ValueError, RecursionError):
        raise ValueError(
            "请核对 JSON 样本、参数数量与范围，展开后限 1–32 组不重复的公开输入"
        ) from None


def branch(stmts: list[ast.stmt]) -> ast.expr:
    if not stmts:
        raise ValueError
    first = stmts[0]
    if isinstance(first, ast.Return) and first.value and len(stmts) == 1:
        return first.value
    if isinstance(first, ast.If) and (not first.orelse or len(stmts) == 1):
        return ast.IfExp(first.test, branch(first.body), branch(first.orelse or stmts[1:]))
    raise ValueError


def validate(expr: ast.expr, names: list[str]) -> None:
    if isinstance(expr, ast.Name) and expr.id in names:
        return
    if isinstance(expr, ast.Constant):
        bounded(expr.value)
        return
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == "len"
        and len(expr.args) == 1
        and not expr.keywords
    ):
        validate(expr.args[0], names)
        return
    if not (
        isinstance(expr, (ast.IfExp, ast.BoolOp, ast.Subscript))
        or isinstance(expr, ast.UnaryOp)
        and isinstance(expr.op, (ast.Not, ast.USub))
        or isinstance(expr, ast.Compare)
        and len(expr.ops) == 1
        and type(expr.ops[0]) in SYMBOLS
        or isinstance(expr, ast.BinOp)
        and type(expr.op) in SYMBOLS
    ):
        raise ValueError
    for child in ast.iter_child_nodes(expr):
        if isinstance(child, ast.expr):
            validate(child, names)


def parse_js(source: str, typed: bool) -> tuple[str, list[str], ast.expr]:
    match = JS.fullmatch(source)
    if not match or not typed and match[3] or "--" in source:
        raise ValueError
    names = []
    for arg in match[2].split(","):
        part = re.fullmatch(rf"\s*({IDENT})\s*(:\s*number)?\s*", arg, re.ASCII)
        if not part or not typed and part[2]:
            raise ValueError
        names.append(part[1])
    op = {"===": "==", "!==": "!="}.get(match[5], match[5])
    # Only two integer operands or parameter identifiers and a single operator.
    for operand in (match[4], match[6]):
        if (
            operand in {"True", "None", "False"}
            or operand not in names
            and not re.fullmatch("-?[0-9]+", operand)
        ):
            raise ValueError
    expr = ast.parse(f"{match[4]} {op} {match[6]}", mode="eval").body
    return match[1], names, expr


def expressions(path: str, raw: bytes) -> Iterator[tuple[str, list[str], ast.expr]]:
    if path.endswith((".js", ".ts")):
        yield parse_js(raw.decode("utf-8-sig"), path.endswith(".ts"))
    elif path.endswith(".py"):
        body = ast.parse(raw.decode("utf-8-sig")).body
        counts = Counter(
            f.name for f in body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
        )
        for fn in body:
            if not isinstance(fn, ast.FunctionDef) or fn.decorator_list or counts[fn.name] != 1:
                continue
            args = fn.args
            if args.kwonlyargs or args.defaults or args.vararg or args.kwarg:
                continue
            try:
                expr = branch(
                    fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
                )
            except ValueError:
                continue
            yield fn.name, [a.arg for a in args.posonlyargs + args.args], expr


def inventory(files: dict[str, bytes], private: re.Pattern[str]) -> Iterator[tuple[Row, ast.expr]]:
    count = 0
    for path, raw in files.items():
        if len(raw) > 131072:
            continue
        try:
            for name, params, expr in expressions(path, raw):
                if (
                    not 1 <= len(params) <= 6
                    or len(set(params)) != len(params)
                    or "len" in params
                    or len(list(ast.walk(expr))) > 80
                    or private.search(" ".join([name, *params, ast.unparse(expr)]))
                ):
                    continue
                try:
                    validate(expr, params)
                except ValueError:
                    continue
                language = (
                    "Python"
                    if path.endswith(".py")
                    else ("TypeScript" if path.endswith(".ts") else "JavaScript")
                )
                yield dict(source=path, function=name, params=params, language=language), expr
                count += 1
                if count >= 32:
                    return
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            continue


def compute(
    expr: ast.expr, env: Row, trace: set[tuple[int, bool]], mutate: ast.Compare | None
) -> Any:
    def visit(child: ast.expr) -> Any:
        return compute(child, env, trace, mutate)

    if isinstance(expr, ast.Name):
        return env[expr.id]
    if isinstance(expr, ast.Constant):
        return expr.value
    if isinstance(expr, ast.Call):
        return len(visit(expr.args[0]))
    if isinstance(expr, ast.Subscript):
        return visit(expr.value)[visit(expr.slice)]
    if isinstance(expr, ast.IfExp):
        choose = bool(visit(expr.test))
        trace.add((id(expr), choose))
        return visit(expr.body if choose else expr.orelse)
    if isinstance(expr, ast.BoolOp):
        for arg in expr.values:
            result = visit(arg)
            if bool(result) == isinstance(expr.op, ast.Or):
                return result
        return result
    if isinstance(expr, ast.UnaryOp):
        value = visit(expr.operand)
        if isinstance(expr.op, ast.Not):
            return not value
        if type(value) is int:
            return -value
        raise ValueError
    if isinstance(expr, ast.Compare):
        op = SYMBOLS[type(expr.ops[0])]
        return OPS[FLIP[op] if expr is mutate else op](visit(expr.left), visit(expr.comparators[0]))
    if isinstance(expr, ast.BinOp):
        left, right = visit(expr.left), visit(expr.right)
        if isinstance(expr.op, ast.Add) and type(left) is str and type(right) is str:
            joined = left + right
            bounded(joined)
            return joined
        if type(left) is not int or type(right) is not int:
            raise ValueError
        output = OPS[SYMBOLS[type(expr.op)]](left, right)
        bounded(output)
        return output
    raise ValueError


def evaluate(expr: ast.expr, target: Row, samples: list[Row]) -> tuple[list[Row], Row]:
    comparisons = [c for c in ast.walk(expr) if isinstance(c, ast.Compare)]
    trace: set[tuple[int, bool]] = set()

    def check(case: Row, mutate: ast.Compare | None = None) -> Row:
        env = dict(zip(target["params"], case["args"], strict=True))
        row = dict(input=case["args"], expected=case["expected"])
        try:
            actual = compute(expr, env, trace if mutate is None else set(), mutate)
            matched = json.dumps(actual, sort_keys=True) == json.dumps(
                case["expected"], sort_keys=True
            )
            return dict(row, actual=actual, result="MATCH" if matched else "MISMATCH")
        except (ValueError, LookupError, TypeError):
            return dict(row, result="UNVERIFIED")

    rows = [check(c) for c in samples]
    counts: Counter[str] = Counter()
    if all(row["result"] == "MATCH" for row in rows):
        for comparator in comparisons:
            statuses = {check(c, comparator)["result"] for c in samples}
            counts[
                "killed"
                if "MISMATCH" in statuses
                else "unknown"
                if "UNVERIFIED" in statuses
                else "survived"
            ] += 1
    return rows, dict(
        branches=sum(isinstance(n, ast.IfExp) for n in ast.walk(expr)) * 2,
        observed=len(trace),
        mutations=len(comparisons),
        **counts,
    )
