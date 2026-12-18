"""Static FastAPI inventory. No imports of user code, no request execution."""

import ast
import re
from typing import TypedDict

from .project_scan import PRIVATE

METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}


class Route(TypedDict):
    file: str
    line: int
    method: str
    path: str | None


class Inventory(TypedDict):
    fastapi: bool
    routes: list[Route]
    total: int


def routes(files: dict[str, bytes]) -> Inventory:
    items: list[Route] = []
    total = 0
    detected = False
    for file, raw in files.items():
        if not file.endswith(".py") or b"fastapi" not in raw:
            continue
        try:
            tree = ast.parse(raw)
        except (ValueError, SyntaxError, RecursionError):
            continue
        constructors: set[str] = set()
        modules: set[str] = set()
        objects: set[str] = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.ImportFrom) and stmt.module in ("fastapi", "fastapi.routing"):
                detected = True
                constructors.update(
                    a.asname or a.name for a in stmt.names if a.name in ("FastAPI", "APIRouter")
                )
            if isinstance(stmt, ast.Import):
                modules.update(a.asname or a.name for a in stmt.names if a.name == "fastapi")
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and isinstance(stmt.value, ast.Call):
                f = stmt.value.func
                if (isinstance(f, ast.Name) and f.id in constructors) or (
                    isinstance(f, ast.Attribute)
                    and isinstance(f.value, ast.Name)
                    and f.value.id in modules
                    and f.attr in ("FastAPI", "APIRouter")
                ):
                    detected = True
                    targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                    objects.update(t.id for t in targets if isinstance(t, ast.Name))
        for fn in tree.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in fn.decorator_list:
                if not (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and isinstance(dec.func.value, ast.Name)
                    and dec.func.value.id in objects
                    and dec.func.attr in METHODS
                ):
                    continue
                total += 1
                if len(items) >= 100:
                    continue
                arg = (
                    dec.args[0]
                    if dec.args
                    else next((k.value for k in dec.keywords if k.arg == "path"), None)
                )
                path = arg.value if isinstance(arg, ast.Constant) else None
                if (
                    not isinstance(path, str)
                    or not re.fullmatch(r"/[\w/{}.-]{0,140}", path)
                    or PRIVATE.search(path)
                ):
                    path = None
                items.append(
                    dict(file=file, line=dec.lineno, method=dec.func.attr.upper(), path=path)
                )
    return dict(fastapi=detected, routes=items, total=total)
