"""Run an approved relation and its observed control under the same import policy."""

import ast
import importlib
import itertools
import json
import runpy
import sys
from pathlib import Path
from typing import Any


def compare(root: Path, case: dict[str, Any]) -> dict[str, Any]:
    evidence: dict[str, Any] = {"status": "INCONCLUSIVE"}
    try:
        module = importlib.import_module(case["module"])
        if (
            not module.__file__
            or Path(module.__file__).resolve() != (root / case["source"]).resolve()
        ):
            raise ValueError
        fn = getattr(module, case["function"])

        def observe(n: int, as_iter: bool) -> list[Any]:
            items = ast.literal_eval(case["items"])
            result = list(itertools.islice(fn(n, iter(items) if as_iter else items), 1025))
            if len(result) > 1024:
                raise OverflowError
            return result

        expected = ast.literal_eval(case["anchor_expected"])
        if any(observe(case["anchor"], b) != expected for b in (False, True)):
            return {**evidence, "error": "原断言未复现，无法外推"}
        n = int(case["args"][0])
        left = observe(n, False)
        evidence["sequence"] = repr(left)[:320]
        right = observe(n, True)
        evidence["iterator"] = repr(right)[:320]
        evidence["actual"] = f"序列 {evidence['sequence']} / 迭代器 {evidence['iterator']}"
        if left == right:
            evidence["status"] = "PASS"
        else:
            evidence["error"] = "两种输入结果不一致，请确认该边界是否适用"
    except Exception as exc:
        evidence["error"] = type(exc).__name__
    return evidence


if __name__ == "__main__":
    invoke = runpy.run_path(str(Path(__file__).with_name("runner.py")))["invoke"]
    root = Path(sys.argv[1]).resolve()
    plan = json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))
    sys.path[:0] = [str(root), str(root / "src")]
    rows = [
        (compare if c["basis"] == "sequence-equivalence" else invoke)(root, c)
        for c in plan["cases"]
    ]
    Path(sys.argv[3]).write_text(json.dumps(rows), encoding="utf8")
