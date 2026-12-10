"""File assertions migrated from the local GUI runtime, with bounded paths."""

import csv
import json
from pathlib import Path
from typing import Any


def verify_file_assertion(assertion: dict[str, Any], *, root: Path) -> dict[str, Any]:
    kind = assertion.get("kind")
    try:
        path = (root / str(assertion.get("path", ""))).resolve()
        if not path.is_relative_to(root.resolve()):
            return {
                "kind": kind,
                "passed": False,
                "error": "file assertion escapes scenario directory",
            }
        if kind == "file_exists":
            passed = path.is_file()
        elif kind == "file_not_empty":
            passed = path.is_file() and path.stat().st_size > 0
        elif kind == "json_parseable":
            json.loads(path.read_text(encoding="utf-8"))
            passed = True
        elif kind == "csv_parseable":
            with path.open(encoding="utf-8", newline="") as stream:
                rows = csv.reader(stream, strict=True)
                first = next(rows, None)
                passed = first is not None and bool(first)
                width = len(first) if first else 0
                for row in rows:
                    passed = passed and len(row) == width
        else:
            return {"kind": kind, "passed": False, "error": f"unsupported file assertion: {kind}"}
        return {"kind": kind, "passed": passed}
    except (OSError, ValueError, csv.Error) as exc:
        return {"kind": kind, "passed": False, "message": str(exc)}
