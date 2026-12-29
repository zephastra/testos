import json

import pytest
from test_agent_review import review, suggest
from test_check_pack import choice, invoke
from test_check_pack import link as link
from test_project_checks import evaluate
from testos_cli import agent_memory, agent_relay, check_pack, connection, outage_check, pack_author


@pytest.mark.parametrize("source", ["database", "message", "cache", "worker"])
def test_delivery(source):
    rule, data = pack_author.example("delivery_trace")
    reference = rule["reference"]
    data["cache"]["events"][0]["value"] = 17

    def check(**changes):
        candidate = {**data, source: dict(data[source], **changes)}
        return evaluate("delivery", reference, candidate)

    assert check()[0] == "PASS"
    event = data[source]["events"][0]
    for name, events in {
        "lost": [],
        "duplicate": [event, event],
        "unexpected": [dict(event, op=3)],
        "mismatch": [dict(event, value=0)],
        "failed": [dict(event, success=False)],
        "late": [dict(event, at_ms=101)],
    }.items():
        gate, facts = check(events=events)
        assert gate == "BLOCK" and facts["sources"][source][name] == 1
        positions = connection.trace_findings(facts)["positions"][source]
        if name == "unexpected":
            assert positions == {"lost": [1]}
        else:
            assert positions[name] == [1]
        assert '"value"' not in json.dumps(facts)
    assert check(events=[dict(event, at_ms=100)])[0] == "PASS"
    for params in [
        dict(events=[], closed=False),
        dict(until_ms=99),
        dict(events=[dict(event, at_ms=151)]),
        dict(events=[dict(event, op=True)]),
    ]:
        assert check(**params)[0] == "INCONCLUSIVE"
    del data[source]
    assert evaluate("delivery", reference, data)[0] == "INCONCLUSIVE"


def test_expected_first_visibility_and_delay():
    from testos_cli import delivery_check, trace_check

    rule, data = pack_author.example("delivery_trace")
    edge = dict(source="database", target="cache", max_lag_ms=20)
    ref = dict(rule["reference"], handoffs=[edge])
    event = data["cache"]["events"][0]
    event["value"] = 17
    requirements = trace_check.evidence_requirements("delivery", ref)
    for t, expected, issue in [
        (19, "BLOCK", "early"),
        (20, "INCONCLUSIVE", "unresolved"),
        (41, "BLOCK", "late"),
        (40, "PASS", ""),
    ]:
        event["at_ms"] = t
        gate, facts = evaluate("delivery", ref, data)
        assert gate == expected
        assert delivery_check.verdict(facts, requirements) == expected
        if issue:
            assert connection.trace_findings(facts)["handoffs"] == [
                dict(index=1, source="database", target="cache", **{issue: [1]})
            ]
        if issue == "unresolved":
            info = connection.explain(dict(gate=gate, trace=facts))
            assert info["category"] == "incomplete_evidence"
            assert info["details"][0]["handoffs"][0]["unresolved"] == [1]
        assert '"op"' not in json.dumps(facts) and '"value"' not in json.dumps(facts)
    facts["handoffs"][0]["max_lag_ms"] = 21
    assert delivery_check.verdict(facts, requirements) == "INCONCLUSIVE"
    del facts["handoffs"]
    assert delivery_check.verdict(facts, requirements) == "INCONCLUSIVE"
    for invalid in (
        edge,
        dict(edge, source="cache", target="database"),
        dict(edge, max_lag_ms=101, target="worker"),
    ):
        with pytest.raises(ValueError):
            delivery_check.Contract.model_validate(dict(ref, handoffs=[edge, invalid]))
    data["cache"]["closed"] = False
    assert evaluate("delivery", ref, data)[0] == "INCONCLUSIVE"


def test_correlated_ids_not_totals():
    rule, data = pack_author.example("delivery_trace")
    rule["reference"]["operations"].append(dict(op=2, value=16))
    for name, stream in data.items():
        stream["events"].append(
            dict(op=2, value=17 if name == "cache" else 16, at_ms=30, success=True)
        )
    gate, facts = evaluate("delivery", rule["reference"], data)
    assert gate == "BLOCK" and facts["sources"]["cache"]["mismatch"] == 2
    assert connection.trace_findings(facts)["positions"] == {"cache": {"mismatch": [1, 2]}}


def test_distinct_delivery_steps_are_not_recurrences():
    rule, data = pack_author.example("delivery_trace")
    rule["reference"]["operations"].append(dict(op=97531, value=17))
    for stream in data.values():
        stream["events"][0]["value"] = 17
        stream["events"].append(dict(op=97531, value=17, at_ms=30, success=True))
    runs = []
    for i, (source, index) in enumerate([("cache", 0), ("cache", 1), ("worker", 0), ("cache", 0)]):
        event = data[source]["events"][index]
        event["value"] = 84321
        gate, facts = evaluate("delivery", rule["reference"], data)
        event["value"] = 17
        report = dict(gate=gate, failed_checks=[1], pack=[dict(index=1, gate=gate, facts=facts)])
        location = agent_memory.location(report)
        assert location["delivery"][0]["positions"] == {source: {"mismatch": [index + 1]}}
        assert not any(s in json.dumps(location) for s in ("97531", "84321"))
        runs.append(dict(gate=gate, receipt=str(i), rules="fixed", location=location))
    groups = agent_memory.failure_patterns(runs, [dict(failure="0", verified_retest="ok")])
    assert len(groups) == 3 and groups[0]["reopened"] == 1 and groups[0]["latest"] == "3"
    facts["sources"]["cache"].pop("positions")
    assert "positions" not in connection.trace_findings(facts)


def test_author_tools(link, tmp_path):
    invoke("plugins", "scaffold", tmp_path / "default")
    assert invoke("plugins", "test", tmp_path / "default")["status"] == "MATCH"
    query = ["--kind", "template", "--connection", link.root]
    for term, method in [("异步", "delivery_trace"), ("中断", "outage_trace")]:
        rows = invoke("plugins", "search", term, *query)
        assert any(r["id"] == method and r["scaffold"][-1] == method for r in rows)
    path = tmp_path / "new-pack"
    invoke("plugins", "scaffold", path, "--starter", "delivery_trace")
    result = invoke("plugins", "test", path)
    assert result["status"] == "MATCH" and result["checks"][0]["actual"] == "BLOCK"
    assert result["execution"] == "NOT_RUN" and "receipt" not in result
    assert result["checks"][0]["sources"]["cache"]["mismatch"] == 1
    old = tmp_path / "previous.json"
    bundle = ["--bundle-file", old]
    invoke("plugins", "bundle", path, *bundle)
    assert "outcomes" not in old.read_text()
    args = ["plugins", "compare", path, *bundle]
    assert invoke(*args)["status"] == "MATCH"
    manifest = path / check_pack.NAME
    changed = json.loads(manifest.read_text())
    changed["checks"][0]["reference"]["deadline_ms"] = 50
    manifest.write_text(json.dumps(changed))
    result = invoke(*args, expected=2)
    assert result["changes"] == [dict(index=1, fields=["reference"])]
    (path / "expectations.json").write_text('{"outcomes":["PASS"]}')
    assert invoke("plugins", "test", path, expected=2)["status"] == "MISMATCH"
    check_pack.file(path, 1).write_text("{}")
    assert (
        invoke("plugins", "test", path, expected=2)["checks"][0]["next_step"]
        == "check_sample_and_revision"
    )
    assert not link.active()


def test_approved_recovery(link, monkeypatch, tmp_path):
    called = []
    original = outage_check.trial

    def count(path, *args):
        called.append(path)
        return original(path, *args)

    monkeypatch.setattr(outage_check, "trial", count)
    rules = []
    for i, method in enumerate(["delivery_trace", "outage_trace"], 1):
        rule, data = pack_author.example(method)
        rules.append(rule)
        check_pack.file(link.project, i).write_text(json.dumps(data))
    (link.project / check_pack.NAME).write_text(
        json.dumps(dict(format="testos-checks/1", checks=rules))
    )
    (link.project / "expectations.json").write_text('{"outcomes":["BLOCK","BLOCK"]}')
    invoke("plugins", "test", link.project, expected=2)
    assert pack_author.inspect(link.project)["required_ready"]
    suggest(link, **choice(link))
    review(link, ["y", "y"])
    assert not called
    first = agent_relay.advance(link, True)
    assert first["gate"] == "BLOCK"
    result = link.result()
    assert result["failed_checks"] == [1, 2]
    details = result["diagnostic"]["details"]
    assert details[0]["sources"] == {"cache": ["mismatch"]}
    assert details[0]["positions"] == {"cache": {"mismatch": [1]}}
    assert details[1]["duplicate"] == [2, 3] and details[1]["lost"] == []
    trials = result["pack"][1]["facts"]["trials"]
    assert [r["effects"] for r in trials] == [1, 2, 2]
    assert all(r["probe"] == 1 and r["timed_out"] for r in trials)
    assert trials[-1]["late_ack"]
    data = pack_author.example("delivery_trace")[1]
    data["cache"]["events"][0]["value"] = 17
    check_pack.file(link.project, 1).write_text(json.dumps(data))
    check_pack.file(link.project, 2).write_text(json.dumps(dict(retry=True, deduplicate=True)))
    suggest(link, tool="propose_retest")
    review(link, ["y"])
    passed = agent_relay.advance(link, True)
    assert passed["parent"] == first["receipt"] and passed["gate"] == "PASS"
    assert passed["previous_result"]["gate"] == "BLOCK"
    assert passed["previous_result"]["receipt"] == first["receipt"]
    assert passed["previous_result"]["diagnostic"]["category"]
    assert len(called) == 6 and all(not p.parent.exists() for p in called)


def test_outage_incomplete_and_no_retry(monkeypatch):
    rule, data = pack_author.example("outage_trace")
    ref = rule["reference"]
    gate, facts = evaluate("outage", ref, dict(data, retry=False))
    assert gate == "BLOCK" and facts["trials"][0]["effects"] == 0
    assert evaluate("outage", dict(ref, delay_ms=10000), data)[0] == "INCONCLUSIVE"
    monkeypatch.setattr(outage_check, "trial", lambda *a: dict(injected=False))
    assert evaluate("outage", ref, data)[0] == "INCONCLUSIVE"
