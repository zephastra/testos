"""The real-client experiment must not pass on unknown events or leak raw traces."""

import json
import runpy
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def pilot():
    pytest.importorskip("mcp")
    return runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "check-local-agent.py")
    )


def stream(*items):
    return (
        "\n".join(json.dumps({"type": "item.completed", "item": item}) for item in items)
        + '\n{"type":"turn.completed"}'
    )


def expected(pilot):
    return [
        dict(
            type="mcp_tool_call",
            server="testos",
            tool=t,
            status="completed",
            arguments="private",
            result={"content": "private"},
        )
        for t in pilot["TOOLS"]
    ]


def test_no_raw_details(pilot):
    calls = expected(pilot)
    items = [
        dict(type="error", message="private websocket timed out"),
        dict(type="tool_call", tool="exec", arguments="private"),
        calls[0],
        dict(type="tool_call", name="private", status="private"),
        dict(type="error", message="private"),
        *calls[1:],
    ]
    trace = pilot["inspect_events"](stream(*items), 0)
    assert "private" not in json.dumps(trace)
    assert trace["errors"] == [
        dict(after_calls=0, categories=["timeout", "websocket"]),
        dict(after_calls=1, categories=["unclassified_error"]),
    ]
    assert trace["events"][1:4] == ["tool:exec", pilot["READ"], "unclassified_tool"]
    assert pilot["client_status"](trace) == "REVIEW"


def test_expected_calls_and_client_failure(pilot):
    calls = expected(pilot)
    for items in (
        calls[::-1],
        calls[1:],
        calls + calls,
        [*calls[:2], dict(calls[2], result={"isError": True})],
    ):
        with pytest.raises(ValueError):
            pilot["client_status"](pilot["inspect_events"](stream(*items), 0))
    with pytest.raises(ValueError):
        pilot["client_status"](pilot["inspect_events"](stream(*calls), 1))
    assert pilot["client_status"](pilot["inspect_events"](stream(*calls), 0)) == "EXPECTED_EVENTS"


@pytest.mark.parametrize(
    "unexpected",
    [
        "private",
        '{"type":"item.started","item":{"type":"command_execution","id":"private"}}',
        '{"type":"item.completed","item":{"type":"mcp_tool_call","server":"private","tool":"private"}}',
        '{"type":"item.completed","item":{"type":"private"}}',
    ],
)
def test_incomplete_or_extra_event(pilot, unexpected):
    trace = pilot["inspect_events"](unexpected + "\n" + stream(*expected(pilot)), 0)
    assert "private" not in json.dumps(trace)
    assert pilot["client_status"](trace) == "REVIEW"


def test_confirmation_read_does_not_allow_another_run(pilot):
    calls = expected(pilot)
    check = pilot["client_status"]
    inspect = pilot["inspect_events"]
    trace = inspect(stream(*calls, calls[0]), 0)
    assert check(trace, True) == "EXPECTED_EVENTS"
    with pytest.raises(ValueError):
        check(trace)
    for attempted in (calls, [*calls, calls[2]], [*calls, calls[0], calls[0]]):
        with pytest.raises(ValueError):
            check(inspect(stream(*attempted), 0), True)
