"""Reproduce sealed, synthetic two-predicate trials. Never evaluate model-supplied code."""

import hashlib
import json
import operator
import re
import sys
from pathlib import Path
from typing import Any

from testos_cli.runtime_review import trial

Row = dict[str, Any]
OPS = {"<": operator.lt, ">": operator.gt, ">=": operator.ge, "<=": operator.le}


def predicate(body: str) -> tuple[str, str, str, str, str]:
    m = re.fullmatch(r"a (>=|<=|>|<) ([0-9]{1,6}) (and|or) b (>=|<=|>|<) ([0-9]{1,6})", body)
    if not m:
        raise ValueError("Invalid predicate")
    return m[1], m[2], m[3], m[4], m[5]


def check(body: str, a: int, b: int) -> bool:
    left, x, join, right, y = predicate(body)
    one, two = OPS[left](a, int(x)), OPS[right](b, int(y))
    return bool(one and two if join == "and" else one or two)


def replay(body: str, cases: list[list[Any]]) -> Row:
    predicate(body)
    if not 1 <= len(cases) <= 6:
        raise ValueError("Invalid test budget")
    examples = []
    for a, b, expected in cases:
        if type(a) is not int or type(b) is not int or type(expected) is not bool:
            raise ValueError("Invalid values")
        examples.append({"args": [a, b], "expected": expected})
    files = {
        "policy.py": f"def check(a,b):\n    return {body}\n".encode(),
        "test_policy.py": b"import policy\n",
    }
    plan = {
        "source": "policy.py",
        "test": "test_policy.py",
        "driver": "pytest",
        "supplement": {"function": "check", "examples": examples},
    }
    runs = [trial(plan, files, None) for _ in range(2)]
    gate = (
        {"PASS": "PASS", "ASSERTION": "BLOCK"}.get(runs[0]["status"], "INCONCLUSIVE")
        if runs[0] == runs[1]
        else "INCONCLUSIVE"
    )
    return {"gate": gate, "runs": runs}


def score(folder: Path, repair: bool = False) -> None:
    data = (folder / "private.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != (folder / "seal").read_text().strip():
        raise ValueError("Fixture changed")
    records = json.loads(data)
    inputs = {
        name: hashlib.sha256((folder / (name + ".json")).read_bytes()).hexdigest()
        for name in ("native", "independent")
    }
    inputs["fixture"] = hashlib.sha256(data).hexdigest()
    if repair:
        if inputs != json.loads((folder / "case-hashes.json").read_text()):
            raise ValueError("Frozen cases changed")
    else:
        with (folder / "case-hashes.json").open("x") as dest:
            json.dump(inputs, dest)
    feedback = []
    results = []
    for arm in ("native", "independent"):
        path = folder / (arm + ".json")
        try:
            answers = json.loads(path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            answers = {}
        for record in records:
            key = record["id"]
            body, oracle = record["body"], record["oracle"]
            row: Row = dict(arm=arm, id=key, clean=body == oracle, gate="INCONCLUSIVE")
            results.append(row)
            cases = answers.get(key) if isinstance(answers, dict) else None
            if not isinstance(cases, list):
                continue
            try:
                row["cases"] = cases
                row["candidate"] = replay(body, cases)
                row["control"] = replay(oracle, cases)
            except (TypeError, ValueError):
                continue
            if row["control"]["gate"] != "PASS":
                continue
            row["gate"] = row["candidate"]["gate"]
            if arm != "independent" or row["gate"] != "BLOCK":
                continue
            failed = [[a, b, v, check(body, a, b)] for a, b, v in cases if v != check(body, a, b)]
            feedback.append(
                dict(id=key, body=body, requirement=record["requirement"], failed=failed)
            )
            if repair:
                response = json.loads((folder / "repair.json").read_text(encoding="utf8"))[key]
                old = predicate(body)
                new = predicate(response)
                if old[1:3] != new[1:3] or old[4] != new[4]:
                    raise ValueError("Unauthorized edit")
                row["patch"] = response
                row["retest"] = replay(response, cases)
                row["reintroduced"] = replay(body, cases)
                row["matches_sealed_rule"] = response == oracle
    file = folder / ("repaired.json" if repair else "results.json")
    with file.open("x", encoding="utf8") as out:
        json.dump(results, out, indent=2)
    if feedback and not repair:
        (folder / "repair.txt").write_text(
            "No tools. Return JSON mapping each id to a corrected predicate "
            "string in the exact original formatting. Only change comparison operators. "
            "Failed rows are [a,b,expected,observed]. " + json.dumps(feedback),
            encoding="utf8",
        )
    for r in results:
        print(r["arm"], r["id"], r["gate"], r.get("retest", {}).get("gate", ""))


if __name__ == "__main__":
    score(Path(sys.argv[1]), "--repair" in sys.argv)
