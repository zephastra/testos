"""Standalone runner for reviewed literal examples. Imports trusted project code only."""

import ast
import importlib
import itertools
import json
import sys
from pathlib import Path
from typing import Any


def invoke(root: Path, case: dict[str, Any]) -> dict[str, Any]:
    try:
        module = importlib.import_module(case["module"])
        if (
            not module.__file__
            or Path(module.__file__).resolve() != (root / case["source"]).resolve()
        ):
            raise ValueError("unexpected module")
        args, kwargs = [], {}
        call = ast.parse("fn(" + ",".join(case["args"]) + ")", mode="eval").body
        if not isinstance(call, ast.Call):
            raise ValueError
        args = [ast.literal_eval(item) for item in call.args]
        kwargs = {item.arg: ast.literal_eval(item.value) for item in call.keywords if item.arg}
        expected = ast.literal_eval(case["expected"])
        actual = getattr(module, case["function"])(*args, **kwargs)
        if case["wrap"]:
            values = itertools.islice(actual, len(expected) + 1)
            actual = {"list": list, "tuple": tuple}[case["wrap"]](values)
        passed = type(actual) is type(expected) and actual == expected
        return {"status": "PASS" if passed else "BLOCK", "actual": repr(actual)[:320]}
    except Exception as exc:
        return {"status": "INCONCLUSIVE", "error": type(exc).__name__}


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    plan = json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))
    sys.path[:0] = [str(root), str(root / "src")]
    outcomes = [invoke(root, c) for c in plan["cases"]]
    Path(sys.argv[3]).write_text(json.dumps(outcomes), encoding="utf8")
