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


@pytest.mark.parametrize(
    "kind,limit,ref,bad,good,incomplete",
    [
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
