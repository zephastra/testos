import pytest
from test_check_pack import invoke
from testos_cli import connection, delivery_check, live_delivery, local_soak, pack_author
from testos_cli.project_scan import fingerprint


def test_consumer_starter(tmp_path):
    dest = tmp_path / "queue"
    invoke("plugins", "scaffold", dest, "--starter", "delivery_consumers")
    assert (dest / "reference.schema.json").exists()
    report = invoke("plugins", "test", dest)
    row = report["checks"][0]
    assert report["status"] == "MATCH" and row["actual"] == "BLOCK"
    assert row["consumers"]["rabbitmq"]["lost"] == row["consumers"]["rabbitmq"]["duplicate"] == 1
    assert row["consumers"]["kafka"]["out_of_order"] == 2


def test_same_count_different_contents():
    rule, payload = pack_author.example("delivery_trace")
    payload["cache"]["events"][0]["value"] = 17
    rule["reference"]["consumers"] = ["kafka"]
    stats = dict(sample=fingerprint(payload), consumers_required=["kafka"])
    logs = dict(kafka=dict(closed=True, events=[dict(op=1, value=17)]))
    exp = dict(capture=fingerprint(stats), logs=logs)
    with pytest.raises(ValueError):
        live_delivery.join_consumers(payload, stats, dict(exp, capture="other"))
    with pytest.raises(ValueError):
        live_delivery.join_consumers(dict(payload, unexpected=True), stats, exp)
    with pytest.raises(ValueError):
        live_delivery.join_consumers(payload, stats, dict(exp, logs={}))
    with pytest.raises(ValueError):
        delivery_check.observe(rule["reference"], payload, 0)
    data, meta = live_delivery.join_consumers(payload, stats, exp)
    assert meta["sample"] == fingerprint(data) and "consumers" not in payload
    assert delivery_check.verdict(delivery_check.observe(rule["reference"], data, 0)) == "PASS"
    data["consumers"]["kafka"]["events"][0]["value"] = 42
    facts = delivery_check.observe(rule["reference"], data, 0)
    assert delivery_check.verdict(facts) == "BLOCK"
    assert connection.trace_findings(facts)["sources"] == {"kafka_consumer": ["mismatch"]}
    assert connection.trace_findings(facts)["positions"] == {"kafka_consumer": {"mismatch": [1]}}
    logs["kafka"]["closed"] = False
    with pytest.raises(ValueError):
        live_delivery.join_consumers(payload, stats, exp)
    data["consumers"] = logs
    assert (
        delivery_check.verdict(delivery_check.observe(rule["reference"], data, 0)) == "INCONCLUSIVE"
    )


def test_order_must_be_requested():
    records = delivery_check.Consumption.model_validate(
        dict(closed=True, events=[dict(op=2, value=2), dict(op=1, value=1)])
    )
    assert delivery_check.consumer_facts({1: 1, 2: 2}, records, False)["out_of_order"] == 0
    assert delivery_check.consumer_facts({1: 1, 2: 2}, records, True)["out_of_order"] == 1
    assert delivery_check.consumer_facts({1: 1, 2: 2}, records, True)["positions"] == {
        "out_of_order": [1]
    }


def test_minute_trend():
    series = dict(
        missing_windows=0,
        windows=[
            dict(seconds=60, p95_ms=i, requests=10, failures=int(2 <= i <= 4)) for i in range(6)
        ],
    )
    result = local_soak.trend(series)
    assert result["median_minute_p95_change_ms"] == 4
    assert result["longest_failure_streak_minutes"] == 3
    assert result["status"] == "OBSERVATION_ONLY" and "gate" not in result
    assert local_soak.trend(dict(series, missing_windows=1))["status"] == "INCOMPLETE"
