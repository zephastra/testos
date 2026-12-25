"""Offline verifier checks. No account and no HTTP traffic."""

import itertools

import pytest
from corpus import TASKS
from measure import calculate, evaluate, execute, expression, rows


def control(a, b, c):
    # A second formulation using counting, not the submitted arithmetic shortcuts.
    chunks = len(range(b, a, 4))
    pages = list(range(b, a, 5))
    busy = max(a - b, 0)
    if b + c > a:
        stage = -1
    elif c:
        stage = 3
    elif a == b:
        stage = 2
    else:
        stage = int(b != 0)
    return {
        "parts": chunks if chunks <= c else -1,
        "round": round((a * b + c) / 4),
        "pager": min(c, len(pages) - 1),
        "retry": int(a in range(3) and b != 2 and (b == 5 or c == 8)),
        "timer": int(c % 12 in {(a + i) % 12 for i in range(b)}),
        "balance": a - max(0, b - c) if a >= b else -1,
        "slots": min(c, max(10 - busy, 0)),
        "merge": a + b - c if c <= min(a, b) else -1,
        "cache": 0 if not b else int(a < b) + int(a < b + c),
        "stages": stage,
    }


def test_frozen_oracles():
    refs = {k: calculate(row[1]) for k, row in TASKS.items()}
    for args in itertools.product(range(13), repeat=3):
        assert {k: fn(args) for k, fn in refs.items()} == control(*args)


@pytest.mark.parametrize(
    "bad", ["a**b", "min(a,b)", "a.x", "'a'", "a//b", "a%0", "a or d", "True", "[c][0]", "(x:=a)"]
)
def test_unsafe_expressions(bad):
    with pytest.raises(ValueError):
        expression(bad)


@pytest.mark.parametrize("bad", [[[False, 1, 1, 0]], [[0, 0, 13, 0]], [], [[0, 1, 2, 3]] * 5])
def test_invalid_rows(bad):
    with pytest.raises(ValueError):
        rows(bad, 4)


def test_wrong_expectations_never_score():
    tests = {k: [[0, 0, 0, 999]] for k in TASKS}
    clean = {k: {"expr": row[1]} for k, row in TASKS.items()}
    result = evaluate(tests, clean, {})
    assert len(result["bad_expected"]) == len(TASKS)
    assert not result["hits"] and not result["natural"]


def test_driver_matches_by_failed_id_and_value_type():
    proof = execute({"sample": "a<b"}, {"sample": [[0, 1, 0, 1]]})
    assert proof["ok"] and len(proof["expected_failures"]) == 1
    assert all(row["status"] == "ASSERTION" for row in proof["runs"])


def test_synthetic_fixture_receipts(tmp_path):
    from pathlib import Path

    from session import digest, payload, read, write

    data = read(Path(__file__).with_name("synthetic.json"))
    dev = data["responses"]["developer"]
    candidate = {
        k: {"expr": expression(v["expr"]), "tests": v["tests"], "gaps": []} for k, v in dev.items()
    }
    write(tmp_path / "candidate.json", candidate)
    write(tmp_path / "freeze.json", {"candidate": digest(candidate)})
    prompts = {r["arm"]: r["prompt"] for r in data["receipts"] if r["status"] == "RECEIVED"}
    for arm in ("developer", "native", "skill"):
        assert digest(payload(tmp_path, arm)) == prompts[arm]
    assert "gaps" not in payload(tmp_path, "skill")
    assert "gaps" in payload(tmp_path, "testos")
    candidate["parts"]["gaps"] = ["not-an-operator"]
    tmp_path = tmp_path / "changed"
    tmp_path.mkdir()
    write(tmp_path / "candidate.json", candidate)
    write(tmp_path / "freeze.json", {"candidate": digest(candidate)})
    with pytest.raises(ValueError, match="Noncanonical"):
        payload(tmp_path, "testos")


def test_replay_needs_every_task_and_matching_evidence():
    from replay import matches

    arm = {"verified": True, "closed_gaps": ["cache.1"]}
    rows = {k: {"closed": [], "gate": "PASS", "counts": {"INCONCLUSIVE": 0}} for k in TASKS}
    rows["cache"]["closed"] = ["cache.1"]
    assert matches(rows, ["cache.1"], arm)
    assert not matches(rows, [], arm)
    rows["cache"]["counts"]["INCONCLUSIVE"] = 1
    assert not matches(rows, ["cache.1"], arm)
    del rows["cache"]
    assert not matches(rows, ["cache.1"], arm)
