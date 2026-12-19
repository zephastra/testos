import json
from pathlib import Path
from typing import Any

import pytest
from testos_cli.guided import planning_reads, review_files
from testos_cli.ui_vision import vision

PROVIDER = {"url": "https://example.invalid", "model": "fixture", "secret": ""}


def test_plan_observe_audit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter(
        [
            {"tool": "list_drivers"},
            {"tool": "read_limits"},
            {"steps": ["ui"], "reason": "preview", "gaps": ["login"]},
        ]
    )
    requests = []

    def ask(base: str, model: Any, body: Any, headers: Any) -> str:
        requests.append(json.dumps(body))
        return json.dumps(next(answers))

    monkeypatch.setattr("testos_cli.ui_vision._request", ask)
    req: dict[str, Any] = {"action": "flow_provider", "prompt": "inspect a site", "guided": True}
    token = vision(tmp_path, req, PROVIDER)["digest"]
    req.update(action="flow_plan", approved=token)
    with pytest.raises(ValueError):
        vision(tmp_path, {**req, "guided": False}, PROVIDER)
    assert not requests
    result = vision(tmp_path, req, PROVIDER)
    assert result["rounds"] == 3 and result["steps"] == ["ui"]
    assert "runtime_verified" in requests[1] and "form_submission" in requests[2]
    records = [
        json.loads(f.read_text())
        for f in (tmp_path / "agent-audit" / result["audit"]).glob("*.json")
    ]
    assert len(records) == 2
    for row in records:
        assert row["record"]["status"] == "SUCCEEDED" and row["audit"]
        assert "inspect a site" not in json.dumps(row)


@pytest.mark.parametrize(
    "unsafe",
    [
        {"tool": "run_submit"},
        {"tool": "list_drivers", "args": {"path": "."}},
        {"tool": "read_limits", "approved": True},
        {"steps": ["report"]},
        {"steps": ["suite"], "reason": "ok", "gaps": [], "approved": True},
        {"steps": ["ui"], "reason": "ok", "gaps": [], "nodes": [{"after": [], "url": "https://x"}]},
    ],
)
def test_invalid_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unsafe: Any) -> None:
    monkeypatch.setattr("testos_cli.ui_vision._request", lambda *args: json.dumps(unsafe))
    req = {"action": "flow_provider", "prompt": "test", "guided": True}
    token = vision(tmp_path, req, PROVIDER)["digest"]
    with pytest.raises(ValueError):
        vision(tmp_path, {**req, "action": "flow_plan", "approved": token}, PROVIDER)


def test_repeated_read_is_denied_and_audited(tmp_path: Path) -> None:
    tools = planning_reads(tmp_path)
    tools.read("list_drivers")
    with pytest.raises(ValueError):
        tools.read("list_drivers")
    assert sorted(
        json.loads(f.read_text())["record"]["status"] for f in tools.folder.glob("*.json")
    ) == ["FAILED", "SUCCEEDED"]


def test_static_review_never_imports_files(tmp_path: Path) -> None:
    marker = tmp_path / "unsafe"
    result = review_files(
        {
            "bad.py": b"def missing(:",
            "main.py": f"open({str(marker)!r},'w')".encode(),
            "invalid.json": b"[",
            "skip.ts": b"?",
        }
    )
    assert result["checked"] == 3 and result["total"] == 2 and not marker.exists()
    assert review_files({})["checked"] == 0


def test_edit_graph_is_bound_and_restricted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = []
    graph = {"steps": ["ui", "suite"], "nodes": [{"after": [], "mobile": True}, {"after": [0]}]}
    req: dict[str, Any] = {
        "action": "flow_provider", "prompt": "add a view", "guided": True, "graph": graph,
    }
    token = vision(tmp_path, req, PROVIDER)["digest"]
    req.update(action="flow_plan", approved=token)
    reply = {**graph, "reason": "adjust", "gaps": []}

    def ask(base: str, model: Any, body: Any, headers: Any) -> str:
        requests.append(body["messages"])
        return json.dumps(reply)

    monkeypatch.setattr("testos_cli.ui_vision._request", ask)
    for patch in (
        {"graph": None}, {"graph": {**graph, "path": "private"}},
        {"graph": {**graph, "nodes": [{"after": [], "url": "private"}, {"after": [0]}]}},
        {"graph": {**graph, "nodes": [{"after": []}, {"after": []}]}},
        {"guided": False},
    ):
        with pytest.raises(ValueError):
            vision(tmp_path, {**req, **patch}, PROVIDER)
    assert not requests
    changes: dict[str, Any]
    for changes in (
        {"steps": ["suite"], "nodes": [{"after": []}]},
        {"nodes": [{"after": [], "mobile": False}, {"after": [0]}]},
        {"nodes": [{"after": []}, {"after": []}]},
        {"nodes": [{"after": [1]}, {"after": []}]},
    ):
        reply.update({**graph, **changes})
        with pytest.raises(ValueError):
            vision(tmp_path, req, PROVIDER)
    reply.update(graph, nodes=[{"after": [], "dark": True}, {"after": [0]}])
    result = vision(tmp_path, req, PROVIDER)
    assert result["nodes"][0] == {"after": [], "dark": True, "mobile": True}
    assert json.dumps(graph) in requests[-1][0]["content"]
    assert requests[-1][-1]["content"] == req["prompt"]
