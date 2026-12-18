"""Content-addressed hints for the editor. Execution always re-parses the source."""

import ast
import hashlib
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import TypedDict


class Hint(TypedDict):
    file: str
    line: int
    kind: str


class Advisory(TypedDict):
    checked: int
    reused: int
    issues: list[Hint]


def hints(raw: bytes) -> list[tuple[int, str]]:
    try:
        tree = ast.parse(raw)
    except (ValueError, SyntaxError, RecursionError):
        return []
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = [*node.args.defaults, *node.args.kw_defaults]
            if any(isinstance(item, (ast.List, ast.Set, ast.Dict)) for item in defaults):
                found.append((node.lineno, "mutable_default"))
        if isinstance(node, ast.Dict):
            seen = set()
            for key in node.keys:
                if isinstance(key, ast.Constant):
                    if key.value in seen:
                        found.append((key.lineno, "duplicate_key"))
                    seen.add(key.value)
        body = getattr(node, "body", None)
        if isinstance(body, list):
            for i, stmt in enumerate(body[:-1]):
                if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                    found.append((body[i + 1].lineno, "unreachable"))
                    break
        if len(found) >= 50:
            break
    return found[:50]


def advisory(
    files: dict[str, bytes], folder: Path, tick: Callable[[str, int], None] | None = None
) -> Advisory:
    folder.mkdir(parents=True, exist_ok=True)
    rows: list[Hint] = []
    checked = reused = 0
    # Only cache clean static hints. Do not cache verdicts, filenames or source.
    with closing(sqlite3.connect(folder / "static-hints.sqlite", timeout=0.2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS clean(id TEXT PRIMARY KEY)")
        for name, raw in files.items():
            if not name.lower().endswith(".py"):
                continue
            checked += 1
            if tick:
                tick("static", len(files))
            key = f"v1-{sys.implementation.cache_tag}-{hashlib.sha256(raw).hexdigest()}"
            if db.execute("SELECT 1 FROM clean WHERE id=?", (key,)).fetchone():
                reused += 1
                continue
            issues = hints(raw)
            if not issues:
                db.execute("INSERT OR IGNORE INTO clean(id) VALUES (?)", (key,))
            for line, kind in issues:
                if len(rows) < 50:
                    rows.append(dict(file=name, line=line, kind=kind))
        db.execute("DELETE FROM clean WHERE rowid <= (SELECT MAX(rowid)-30000 FROM clean)")
    return dict(checked=checked, reused=reused, issues=rows)
