import json
import os
from pathlib import Path
from threading import Thread
from typing import Any

import httpx
import pytest
from testos_cli import ui_client
from testos_cli.ui_connect import server
from testos_cli.ui_vision import vision
from testos_gui.tour import fixtures, run_tour


def test_flow_draft_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    requests = []
    result: dict[str, Any] = {"steps": ["suite", "ui"], "reason": "check code first", "gaps": []}

    class Model:
        status = 200

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def request(self, method: str, path: str, body: bytes, headers: Any) -> None:
            requests.append(json.loads(body))

        def getresponse(self) -> "Model":
            return self

        def read(self, size: int) -> bytes:
            choice = {"finish_reason": "stop", "message": {"content": json.dumps(result)}}
            return json.dumps({"choices": [choice]}).encode()

        def close(self) -> None:
            pass

    monkeypatch.setattr("testos_cli.ui_vision.http.client.HTTPSConnection", Model)
    model = {"url": "https://example.invalid", "model": "mock", "secret": "fixture-secret"}
    req = dict(action="flow_provider", prompt="check project then layout", ticket="internal-42")
    req["approved"] = vision(tmp_path, req, model)["digest"]
    req["action"] = "flow_plan"
    with pytest.raises(ValueError):
        vision(tmp_path, {**req, "prompt": "changed"}, model)
    with pytest.raises(ValueError):
        vision(tmp_path, req, {**model, "model": "changed"})
    assert not requests
    assert vision(tmp_path, req, model) == result
    assert requests[0]["messages"][1]["content"] == req["prompt"]
    assert req["ticket"] not in json.dumps(requests)
    assert "fixture-secret" not in json.dumps(requests)
    result["questions"] = ["Which visible result is expected?"]
    assert vision(tmp_path, req, model)["questions"] == result["questions"]
    result["questions"] = ["x"] * 4
    with pytest.raises(ValueError):
        vision(tmp_path, req, model)
    del result["questions"]
    result["nodes"] = [{"after": []}, {"after": [0], "mobile": True, "dark": True}]
    assert vision(tmp_path, req, model)["nodes"][1]["mobile"]
    for unsafe in ({"after": [1]}, {"after": [], "url": "other"}, {"after": [], "dark": 1}):
        result["nodes"] = [{"after": []}, unsafe]
        with pytest.raises(ValueError):
            vision(tmp_path, req, model)
    del result["nodes"]
    result["steps"] = ["unknown"]
    with pytest.raises(ValueError):
        vision(tmp_path, req, model)
    assert not list(tmp_path.iterdir())


def test_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def empty_run(*args: Any, **kwargs: Any) -> tuple[list[Any], dict[str, bytes]]:
        return [], {}

    monkeypatch.setattr(ui_client, "run_tour", empty_run)
    preview = ui_client.dispatch(tmp_path, {"action": "preview", "sample": True})
    other = ui_client.dispatch(tmp_path, {
        "action": "run", "sample": True,
        "approved": preview["digest"], "ticket": preview["ticket"],
    })
    origin = "http://localhost:3001"
    with server(origin, "sample", tmp_path, 0) as srv:
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(trust_env=False) as cli:
                target = f"http://127.0.0.1:{srv.server_port}/tour"
                payload = {"action": "preview", "sample": True}
                assert cli.post(target, json=payload).status_code == 403
                headers = {"Origin": origin}
                assert cli.post(target, json=payload, headers=headers).status_code == 403
                headers["Authorization"] = "Bearer sample"
                current = cli.post(target, json=payload, headers=headers).json()
                assert "digest" in current
                def post(**body: Any) -> httpx.Response:
                    return cli.post(target, json=body, headers=headers)

                assert not post(action="history").json()["items"]
                for action in ("archive", "retest", "progress", "image", "provider", "vision"):
                    assert post(
                        action=action, ticket=preview["ticket"], sha=other["sha"]
                    ).status_code == 403
                assert post(
                    action="run", sample=True, approved=current["digest"], ticket=preview["ticket"]
                ).status_code == 403
                assert post(
                    action="run", sample=True, approved="wrong", ticket=current["ticket"]
                ).status_code == 403
                run = post(
                    action="run", sample=True, approved=current["digest"], ticket=current["ticket"]
                ).json()
                assert post(action="progress", ticket=current["ticket"]).status_code == 200
                assert post(
                    action="run", sample=True, approved=current["digest"], ticket=current["ticket"]
                ).status_code == 403
                rows = post(action="history").json()["items"]
                assert [r["ticket"] for r in rows] == [current["ticket"]]
                archived = post(action="archive", ticket=current["ticket"], sha=run["sha"])
                assert archived.json()["plan"] == current["plan"]
                headers["Origin"] = "https://example.invalid"
                assert cli.post(target, json=payload, headers=headers).status_code == 403
        finally:
            srv.shutdown()
            thread.join()


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Chromium")
def test_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[Any] = []
    events: list[dict[str, Any]] = []

    async def runner(plan: Any, mock: Any, progress: Any) -> Any:
        assert mock is None
        captured.append(plan)
        def record(row: dict[str, Any]) -> None:
            events.append(row)
            progress(row)

        return await run_tour(plan, fixtures(len(captured) == 1), record)

    monkeypatch.setattr(ui_client, "run_tour", runner)
    req = {
        "action": "preview",
        "pixels": True,
        "url": "http://127.0.0.1/",
        "pages": ["/orders"],
        "toggles": [{"path": "/orders", "test_id": "filters"}],
    }

    def call(**changes: Any) -> dict[str, Any]:
        return ui_client.dispatch(tmp_path, {**req, **changes})

    preview = call()
    sha = preview["digest"]
    ticket = preview["ticket"]
    with pytest.raises(ValueError):
        call(action="run", approved=sha, ticket=ticket, pages=[])
    out = call(action="run", approved=sha, ticket=ticket)
    assert out["report"]["status"] == "REVIEW"
    assert [(e["page"], e["stage"]) for e in events] == [
        (0, "navigate"), (0, "layout"), (1, "navigate"), (1, "layout"), (1, "controls")
    ]
    assert call(action="progress", ticket=ticket)["stage"] == "report"
    node = out["report"]["runs"][0]["nodes"][0]
    ref = {"ticket": ticket, "key": node["key"], "sha": node["sha256"]}
    model = {"url": "https://example.invalid/v1", "secret": "local-fixture", "model": "fixture"}
    calls: list[Any] = []

    class Stub:
        status = 200

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def request(self, verb: str, path: str, body: bytes, headers: Any) -> None:
            calls.append(json.loads(body))

        def getresponse(self) -> Any:
            return self

        def read(self, limit: int) -> bytes:
            return b'{"choices":[{"finish_reason":"stop","message":{"content":"review"}}]}'

        def close(self) -> None:
            pass

    monkeypatch.setattr("testos_cli.ui_vision.http.client.HTTPSConnection", Stub)
    digest = vision(tmp_path, {**ref, "action": "provider"}, model)["digest"]
    request = {**ref, "action": "vision", "approved": digest}
    with pytest.raises(ValueError):
        vision(tmp_path, request, {**model, "model": "other"})
    assert not calls
    assert vision(tmp_path, request, model)["review"] == "review"
    assert len(calls) == 1 and "local-fixture" not in json.dumps(calls)
    assert (
        calls[0]["messages"][1]["content"][1]["image_url"]["url"]
        == call(action="image", **ref)["image"]
    )
    signal = tmp_path / ticket / "retest.request"
    signal.write_text("wrong")
    assert call(action="retest", ticket=ticket, sha=out["sha"])["waiting"]
    signal.write_text(out["sha"])
    folder = tmp_path / ticket
    for name in (node["key"] + ".png", "agent.json", "manifest.json", "report.html"):
        evidence = folder / name
        original = evidence.read_bytes()
        evidence.unlink()
        with pytest.raises(ValueError, match="原始证据"):
            call(action="retest", ticket=ticket, sha=out["sha"])
        evidence.write_bytes(b"{}")
        with pytest.raises(ValueError, match="原始证据"):
            call(action="retest", ticket=ticket, sha=out["sha"])
        evidence.write_bytes(original)
        assert not (folder / "retest.consumed").exists()
        assert len(captured) == 1
    again = call(action="retest", ticket=ticket, sha=out["sha"])
    assert again["report"]["retest"] == "NOT_REPRODUCED_IN_SCOPE"
    with pytest.raises(FileExistsError):
        call(action="retest", ticket=ticket, sha=out["sha"])
    assert len(captured) == 2 and captured[0] == captured[1]
    assert len(call(action="history")["items"]) == 2
    assert call(action="archive", ticket=ticket, sha=out["sha"]) == out
    assert call(
        action="archive", ticket=again["report"]["run_id"], sha=again["sha"]
    )["report"]["original"] == ticket
    with pytest.raises(ValueError):
        call(action="archive", ticket="../outside", sha=out["sha"])
    with pytest.raises(ValueError):
        call(action="archive", ticket=ticket, sha=again["sha"])
    (tmp_path / ticket / "plan.json").write_text("{}")
    with pytest.raises(ValueError):
        call(action="archive", ticket=ticket, sha=out["sha"])
    assert any(r["status"] == "UNVERIFIED" for r in call(action="history")["items"])
