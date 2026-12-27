from pathlib import Path
from typing import Any

import pytest
from testos_cli import agent_guide, client_link, client_manager, connection


@pytest.mark.parametrize("client", connection.CLIENTS)
def test_undo(tmp_path: Path, client: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_manager.link_check, "diagnose", lambda *args: dict(status="READY"))
    cfg = tmp_path / connection.CLIENTS[client]
    original = (
        b'# preserved\nkey="other-setting"\n' if client == "codex" else b'{"key":"other-setting"}'
    )
    cfg.write_bytes(original)

    def call(n: int, action: str, digest: str = "") -> dict[str, Any]:
        project = tmp_path / str(n)
        project.mkdir(exist_ok=True)
        return client_manager.manage(
            project, client, action, digest, config=cfg, link_dir=tmp_path / f"link-{n}"
        )

    one = call(1, "apply", call(1, "preview")["digest"])
    assert one["undo"] and one["client_session"] == "NOT_RUN"
    initial = cfg.read_bytes()
    assert b"other-setting" not in client_link.sidecars(cfg)[1].read_bytes()
    cfg.write_bytes(initial + b" ")
    with pytest.raises(ValueError):
        call(1, "undo", one["digest"])
    assert not call(1, "preview")["undo"]
    cfg.write_bytes(initial)
    assert call(1, "undo", one["digest"])["status"] == "RESTORED"
    assert client_link.load(cfg.read_bytes(), client) == client_link.load(original, client)
    call(1, "apply", call(1, "preview")["digest"])
    next_project = call(2, "preview")
    assert next_project["status"] == "SWITCH"
    two = call(2, "apply", next_project["digest"])
    call(2, "undo", two["digest"])
    assert cfg.read_bytes() == initial
    assert call(1, "preview")["status"] == "CURRENT"


def test_incomplete_evidence_keeps_scope() -> None:
    checks: list[dict[str, Any]] = [
        dict(index=i, reasons=[], observed=True, memory=dict(recurrences=0, last_failure=None))
        for i in (1, 2, 3)
    ]
    checks[1].update(prior="BLOCK", reasons=["prior_unresolved"])
    checks[2].update(observed=False)
    assert [r["index"] for r in agent_guide.regression_queue(checks, 0)] == [2, 3]
    assert not agent_guide.regression_queue(checks, 0)[1]["recommend"]
    assert [r["index"] for r in agent_guide.regression_queue(checks, 1)] == [2, 1, 3]
