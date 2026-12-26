import json

import pytest
import typer
from testos_cli import connection, trace_check
from testos_cli.local_retest import write

base = dict(profile="e" * 64, requests=100, failed=0, p95_us=1000, valid=True)
delivery = dict(id="private-example", elapsed_ms=40, success=True)
process = dict(
    samples=[dict(elapsed_ms=0, rss_bytes=100), dict(elapsed_ms=30, rss_bytes=200)],
    complete=True,
    survivors=0,
    exit_code=0,
)


def sequence(*ids):
    return dict(ordered=True, closed=True, deliveries=[dict(delivery, id=key) for key in ids])


@pytest.mark.parametrize(
    "kind,limit,ref,bad,good,incomplete",
    [
        (
            "sequence",
            50,
            dict(streams=[["private-example", "b"], ["c", "d"]]),
            sequence("b", "c", "private-example", "d"),
            sequence("c", "private-example", "d", "b"),
            dict(sequence("private-example", "b", "c", "d"), ordered=False),
        ),
        (
            "queue",
            50,
            dict(submitted=["private-example"]),
            dict(closed=True, deliveries=[delivery, delivery]),
            dict(closed=True, deliveries=[delivery]),
            dict(closed=False, deliveries=[]),
        ),
        (
            "process",
            200,
            dict(exit_code=0, max_gap_ms=30, min_duration_ms=30),
            dict(process, survivors=1),
            process,
            dict(process, complete=False),
        ),
        (
            "latency",
            10,
            base,
            dict(base, p95_us=1101),
            dict(base, p95_us=1100),
            dict(base, requests=1),
        ),
    ],
)
def test_trace_lifecycle(tmp_path, kind, limit, ref, bad, good, incomplete):
    root = tmp_path / "source"
    root.mkdir()
    link = tmp_path / "link"
    connection.start(link, root)
    project = connection.operator(link)
    write(root / "reference.json", ref)
    trace_check.trace_plan(kind, limit, link)

    def check(trace, retry):
        (root / "trace.json").write_text(json.dumps(trace))
        pin = connection.publish(project, None, retry, None, False)["approval_digest"]
        connection.publish(project, None, retry, pin, False)
        project.inspect()
        result = project.run()
        assert result == project.result() and "private-example" not in json.dumps(result)
        return result

    assert check(bad, False)["gate"] == "BLOCK"
    assert check(good, True)["gate"] == "PASS"
    assert project.inspect_project()["history"]["total_regressions"] == 1
    assert check(incomplete, True)["gate"] == "INCONCLUSIVE"
    (root / "reference.json").write_text("{}")
    with pytest.raises(typer.BadParameter, match="Check plan"):
        connection.publish(project, None, True, None, False)


@pytest.mark.parametrize(
    "events,field,expected",
    [
        (("a", "c", "d", "b"), "reordered_streams", 0),
        (("b", "a", "d", "c"), "reordered_streams", 2),
        (("a", "a", "b", "d", "c"), "duplicates", 1),
        (("a", "b", "d"), "missing", 1),
        (("c", "a", "b", "d", "extra"), "unexpected", 1),
    ],
)
def test_independent_streams(events, field, expected):
    plan = trace_check.Limits(
        format="trace-check/1", kind="sequence", reference="r.json", candidate="a.json", limit=40
    )
    ref = {"streams": [["a", "b"], ["c", "d"]]}
    facts = trace_check.observe(plan, ref, sequence(*events))
    assert facts[field] == expected
    assert trace_check.verdict(plan, facts) == ("BLOCK" if expected else "PASS")
    for streams in ([["a", "b"], ["b", "c"]], [["x"]], [[]]):
        with pytest.raises(ValueError):
            trace_check.observe(plan, {"streams": streams}, sequence(*events))
