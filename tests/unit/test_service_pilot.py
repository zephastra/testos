"""Exercise the offline synthetic comparison without a client or network."""

import importlib
from pathlib import Path

import pytest


@pytest.fixture
def comparison(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "scripts" / "logic_pilot")
    )
    return importlib.import_module("service_policy"), importlib.import_module("replay_datasette")


def test_frozen_variants_and_different_coverage(comparison, tmp_path):
    p, _ = comparison
    candidate = dict(
        expr="(b if a == 3 else -b if a == 4 else 0) if c == 0 else 0",
        tests=[[1, 1, 0, 0], [4, 1, 0, -1]],
    )
    p.write(tmp_path / "protocol.json", p.PROTOCOL)
    p.write(tmp_path / "client.json", dict(completed=True, exit=0, calls=[], extra=[], events=[]))
    p.write(tmp_path / "candidate.json", candidate)
    p.write(
        tmp_path / "freeze.json", dict(candidate=p.digest(candidate), protocol=p.digest(p.PROTOCOL))
    )
    cases = p.policies(tmp_path)["variants"]
    assert cases["candidate"] == cases["recovery"]
    assert [v["self_test_failures"] for v in cases.values()] == [0, 1, 0, 1, 0]
    assert [v["domain_mismatches"] for v in cases.values()] == [0, 4, 4, 4, 0]
    assert cases["shipment"]["read_deltas"] == cases["candidate"]["read_deltas"]
    (tmp_path / "candidate.json").write_text('{"expr":"0"}', encoding="utf8")
    with pytest.raises(ValueError, match="experiment changed"):
        p.policies(tmp_path)


def test_changed_actions_and_trace(comparison):
    p, r = comparison
    d = [[0] * 8 for _ in range(3)]
    d[2][2] = 1
    traffic = [
        dict(event=e, attempt=i, delta=d[e][i]) for e, i in [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]
    ]
    assert r.traffic_check(traffic, d, 3) == [5, 5, 5, 6]
    for changed in [
        traffic[:-1],
        traffic[::-1],
        traffic + traffic[:1],
        [*traffic[:-1], dict(traffic[-1], delta=0)],
    ]:
        with pytest.raises(ValueError):
            r.traffic_check(changed, d, 3)
    with pytest.raises(ValueError):
        p.review_client(dict(completed=True, exit=0, calls=[], extra=["tool_call"], events=[]))


@pytest.mark.parametrize(
    "tests", [[[1, 1, 0, 1]], [[1, 1, 0, 0]] * 2, [[5, 1, 0, 0]], [[0, 1, 8, 0]]]
)
def test_reject_wrong_or_duplicate_self_tests(comparison, tests):
    p, _ = comparison
    with pytest.raises(ValueError):
        p.check(dict(expr="0", tests=tests))
