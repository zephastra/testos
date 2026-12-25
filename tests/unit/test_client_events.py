"""The real-client experiment must not pass on unknown events or leak raw traces."""

import hashlib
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


def test_client_build_suffix_and_unrecognized_text(pilot):
    version = pilot["cli_version"]
    for tag in ("0.180.0", "0.180.0-alpha.5", "0.180.0-alpha.5.1"):
        assert version("codex-cli " + tag + "\n") == tag
    assert version("codex-cli 0.180.0-alpha.5.1 private") == "unknown"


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
    assert trace["attempts"][0]["after_calls"] == 0
    assert trace["attempts"][1]["after_calls"] == 1
    assert "reply_sha" not in trace
    assert "request_sha" not in trace


def test_synthetic_mcp_reply_binding_and_redaction(pilot):
    value = {"checks": [{"kind": "private"}], "verified": 1}
    block = {"type": "text", "text": json.dumps(value)}
    result = {"content": [block], "structuredContent": value}
    digest = pilot["ui_reply_digest"]
    assert digest(result) == pilot["fingerprint"](value)
    assert digest(dict(result, structured_content={"verified": 0})) is None
    assert digest(dict(result, content=[block, block])) is None
    for text in ("private", "[]", '{"a":1,"a":2}', '{"a":NaN}', None):
        assert digest({"content": [dict(block, text=text)]}) is None
    calls = expected(pilot)
    calls[0]["result"] = result
    calls[0]["arguments"] = {"receipt": "private"}
    raw = stream(dict(type="tool_call", tool="exec", id="private"), *calls)
    trace = pilot["inspect_events"](raw, 0, ui_receipts=True)
    assert trace["attempts"] == [
        dict(
            after_calls=0, category="tool:exec", name_only=True, has_parent=False, has_status=False
        )
    ]
    assert trace["reply_sha"] == [digest(result), None, None]
    assert trace["request_sha"] == [pilot["fingerprint"]({"receipt": "private"}), None, None]
    assert "private" not in json.dumps(trace)
    assert pilot["client_status"](trace) == "REVIEW"


def test_verified_replies_cannot_clear_extra_events_or_missing_evidence(tmp_path, pilot):
    check = runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "oss_ui" / "check_path_client.py")
    )["check_live"]
    tool = "get_ui_check_result"
    value = {"verified": 1, "business_result": "INCONCLUSIVE"}
    started = dict(prompt_sha=hashlib.sha256(b"check").hexdigest(), ui_receipts=True)
    (tmp_path / "started.json").write_text(json.dumps(started))
    trace = dict(
        calls=[dict(tool=tool, complete=True)],
        events=[tool],
        completed=True,
        exit=0,
        diagnostics=[],
        errors=[],
        attempts=[],
        extra=[],
        reply_sha=[pilot["fingerprint"](value)],
    )
    path = tmp_path / "client.json"
    path.write_text(json.dumps(trace))
    check(tmp_path, "check", [tool], tmp_path, value, "")
    with pytest.raises(AssertionError, match="Changed client prompt"):
        check(tmp_path, "other", [tool], tmp_path, value, "")
    for altered in (
        dict(attempts=[{}]),
        dict(errors=[{}]),
        dict(extra=["tool_call"]),
        dict(events=["tool:exec", tool]),
        dict(reply_sha=[None]),
        dict(reply_sha=[]),
        dict(reply_sha=["a" * 64]),
        dict(calls=[]),
        dict(exit=1),
    ):
        path.write_text(json.dumps(dict(trace, **altered)))
        with pytest.raises(AssertionError):
            check(tmp_path, "check", [tool], tmp_path, value, "")


def test_trial_transport_is_narrow_and_opt_in(pilot):
    args = pilot["transport_args"]
    assert args("default") == []
    overrides = " ".join(args("http"))
    assert "requires_openai_auth=true" in overrides and "supports_websockets=false" in overrides
    assert "base_url" not in overrides
    with pytest.raises(ValueError):
        args("private")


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
