import json

import pytest
from test_agent_review import review, suggest
from test_check_pack import MANIFEST, choice, invoke
from test_check_pack import link as link
from test_project_checks import evaluate
from testos_cli import agent_relay, check_pack, local_soak, pack_author


def test_setup_and_plan(link):
    root = link.bound_project()
    (root / check_pack.NAME).unlink()
    (root / "requirements.txt").write_text("asyncpg\nredis\naio-pika\naiokafka\nprivate_example")
    setup = link.inspect_project()["guide"]["delivery_setup"]
    assert {s["observer"] for s in setup["observers"]} >= {
        "postgresql_live_projection",
        "redis_observer",
        "rabbitmq_observer",
        "kafka_observer",
    }
    assert "private_example" not in json.dumps(setup)
    assert "setup-redis:queue" in setup["missing"] and not setup["runtime_verified"]
    args = [
        "delivery-plan",
        "--connection",
        link.root,
        "--operations",
        "[[1,17],[2,23]]",
        "--deadline-ms",
        "2000",
        "--sequential",
        "--retained",
        "kafka",
        "--consumers",
        "rabbitmq",
    ]
    edge = dict(source="database", target="message", max_lag_ms=500)
    plain = invoke(*args)
    invoke(*args, "--handoffs", json.dumps([edge, edge]), expected=2)
    args.extend(["--handoffs", json.dumps([edge])])
    invoke(*args, "--approve", plain["digest"], expected=2)
    preview = invoke(*args)
    assert not (root / check_pack.NAME).exists() and preview["execution"] == "NOT_RUN"
    invoke(*args, "--approve", "0" * 64, expected=2)
    invoke(*args, "--approve", preview["digest"])
    path = root / check_pack.NAME
    assert json.loads(path.read_text()) == preview["plan"]
    assert check_pack.manifest(root).checks[0].reference["sequential"]
    step = link.inspect_project()["guide"]["delivery_setup"]["checks"][0]
    assert step["handoffs"] == [edge]
    assert step["missing"] == ["setup-broker:kafka"] and step["exports"] == ["rabbitmq"]
    invoke(*args, "--approve", preview["digest"], expected=2)


@pytest.mark.parametrize("pairs", ["[[1,2]]", "[[true,2],[3,4]]", "[[1,1],[1,2]]", "{}"])
def test_refuse_bad_plan(link, pairs):
    path = link.bound_project() / check_pack.NAME
    path.unlink()
    invoke(
        "delivery-plan",
        "--connection",
        link.root,
        "--operations",
        pairs,
        "--deadline-ms",
        "1500",
        "--sequential",
        expected=2,
    )
    assert not path.exists()


def test_reuse_registered_expectations(link, monkeypatch):
    from testos_cli import async_observation

    root = link.bound_project()
    (root / check_pack.NAME).unlink()
    common = dict(port=12345, user="observer", password_file="private-location", deadline_ms=4000)
    queue = async_observation.Profile(
        **common, key="testos:one", mode="queue", submitted=["1", "2"], limit_ms=4000
    )
    cache = async_observation.Profile(
        **common, key="testos:two", mode="eventual", initial="[]", expected="[[1,17],[2,23]]"
    )
    monkeypatch.setattr(
        async_observation, "configured", lambda root, mode: queue if mode == "queue" else cache
    )
    args = ["delivery-plan", "--connection", link.root, "--from-profiles", "--sequential"]
    preview = invoke(*args)
    assert "private-location" not in json.dumps(preview)
    assert preview["plan"]["checks"][0]["reference"]["operations"][-1]["value"] == 23
    invoke(*args, "--operations", "[[1,2],[2,4]]", expected=2)
    cache.expected = "[[1,17],[2,24]]"
    invoke(*args, "--approve", preview["digest"], expected=2)
    cache.expected = "[[2,23],[1,17]]"
    invoke(*args, expected=2)
    assert not (root / check_pack.NAME).exists()


def test_sequence_and_tie(tmp_path):
    path = tmp_path / "seq"
    invoke("plugins", "scaffold", path, "--starter", "delivery_sequence")
    result = invoke("plugins", "test", path)
    assert result["checks"][0]["sequence"]["early"] == [2]
    ref = check_pack.manifest(path).checks[0].reference
    data = json.loads(check_pack.file(path, 1).read_text())
    for at, gate in [(60, "INCONCLUSIVE"), (50, "PASS"), (61, "BLOCK")]:
        data["cache"]["events"][0]["at_ms"] = at
        assert evaluate("delivery", ref, data)[0] == gate
    assert evaluate("delivery", dict(ref, sequential=False), data)[0] == "PASS"
    data["worker"]["closed"] = False
    assert evaluate("delivery", ref, data)[0] == "INCONCLUSIVE"


def test_reuse_requires_exact_rule(link):
    suggest(link, **choice(link))
    review(link, ["y", "y"])
    assert agent_relay.advance(link, True)["gate"] == "BLOCK"
    receipt = link.result()["receipt"]
    path = link.bound_project() / check_pack.NAME
    doc = json.loads(json.dumps(MANIFEST))
    doc["checks"].reverse()
    path.write_text(json.dumps(doc))
    info = link.inspect_project()
    row = info["guide"]["pack"]["checks"][1]
    assert "prior" not in row and row["memory"]["related_failures"][0]["failure"] == receipt
    assert "prior_rule_failure" in row["reasons"]
    assert info["focus"]["regression_review"][0]["index"] == 2
    doc["checks"][1]["reference"]["records"][0]["key"] = 99
    path.write_text(json.dumps(doc))
    assert "related_failures" not in link.inspect_project()["guide"]["pack"]["checks"][1]["memory"]


def test_parallel_retry():
    rule, sample = pack_author.example("outage_trace")
    ref = dict(rule["reference"], faults=["parallel_retry"])
    for dedup, expected in [(False, "BLOCK"), (True, "PASS")]:
        gate, facts = evaluate("outage", ref, dict(sample, deduplicate=dedup))
        assert gate == expected
        assert facts["trials"][0]["effects"] == (1 if dedup else 5)
        assert facts["trials"][0]["replays"] == 4 and facts["cleaned"]
    assert evaluate("outage", ref, dict(sample, retry=False))[0] == "INCONCLUSIVE"


def test_trend_episodes():
    windows = [dict(seconds=60, failures=n, requests=10, p95_ms=5) for n in (0, 1, 3, 0, 0, 2)]
    out = local_soak.trend(dict(missing_windows=0, windows=windows))
    assert out["failure_episodes"] == 2 and out["clean_minutes_at_end"] == 0
    assert out["recent_episodes"] == [
        dict(first=2, last=3, failures=4, next_clean=4),
        dict(first=6, last=6, failures=2, next_clean=None),
    ]
    windows[0]["p95_ms"] = None
    assert local_soak.trend(dict(missing_windows=0, windows=windows))["status"] == "INCOMPLETE"


def test_pack_review(tmp_path):
    folder = tmp_path / "author"
    invoke("plugins", "scaffold", folder, "--starter", "delivery_sequence")
    preview = invoke("plugins", "review", folder)
    assert preview["examples"] == "MATCH" and preview["release"] == "UNDECIDED"
    old = tmp_path / "old.json"
    invoke("plugins", "bundle", folder, "--bundle-file", old, "--digest", preview["digest"])
    file = folder / check_pack.NAME
    doc = json.loads(file.read_text())
    doc["checks"][0].update(required=False)
    doc["checks"][0]["reference"]["deadline_ms"] += 1
    file.write_text(json.dumps(doc))
    result = invoke("plugins", "review", folder, "--bundle-file", old)
    assert set(result["changes"][0]["review"]) == {"now_optional", "expectation_changed"}
    dest = tmp_path / "unreviewed.json"
    invoke(
        "plugins",
        "bundle",
        folder,
        "--bundle-file",
        dest,
        "--digest",
        preview["digest"],
        expected=2,
    )
    assert not dest.exists()
    (folder / "expectations.json").write_text(json.dumps(dict(outcomes=["PASS"])))
    assert invoke("plugins", "review", folder, expected=2)["examples"] == "MISMATCH"
