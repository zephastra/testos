"""Advisory screenshot review stays separate from the run and its verdict."""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
from testos_cli import ui_client, ui_vision
from testos_cli.ui_report import fingerprint
from testos_gui.tour import Tour, run_tour

FINDING = dict(kind="clipping", region="W", observation="Visible cut", check="Check width")


@pytest.mark.parametrize(
    "raw",
    [
        "PASS",
        "[]",
        '{"status":"none","status":"none","findings":[]}',
        '{"status":"findings","findings":[]}',
        '{"status":"none","findings":[],"gate":"PASS"}',
        *[
            json.dumps(dict(status="findings", findings=[dict(FINDING, **change)]))
            for change in (
                {"region": "outside"},
                {"kind": "approve"},
                {"check": ""},
                {"observation": "a" * 221},
                {"url": "remote"},
                {"check": None},
            )
        ],
        json.dumps(dict(status="none", findings=[FINDING])),
        json.dumps(dict(status="findings", findings=[FINDING] * 6)),
    ],
)
def test_invalid_visual_reviews_fail_closed(raw: str) -> None:
    with pytest.raises(ValueError):
        ui_vision.visual_review(raw)


def test_review_binding_and_scope(tmp_path: Path, monkeypatch: Any) -> None:
    folder = tmp_path / ("a" * 32)
    folder.mkdir()
    path = folder / "chromium-desktop-light-p0.png"
    path.write_bytes(b"synthetic")
    model = dict(url="https://example.invalid/v1", model="test", secret="", revision=1)
    ref = dict(
        format="visual.v1", ticket=folder.name, key=path.stem, sha=fingerprint(path.read_bytes())
    )
    sent = []

    def respond(base: str, model: Any, body: Any, headers: Any) -> str:
        sent.append(body)
        return json.dumps(dict(status="findings", findings=[FINDING]))

    monkeypatch.setattr(ui_vision, "_request", respond)
    token = ui_vision.vision(tmp_path, dict(ref, action="provider"), model)["digest"]
    req = dict(ref, action="vision", approved=token)
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, dict(req, format="other"), model)
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, {k: v for k, v in req.items() if k != "format"}, model)
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, req, dict(model, revision=2))
    assert not sent
    res = ui_vision.vision(tmp_path, dict(req, prompt="private", hints=["private"]), model)
    assert res["digest"] == token and res["reference"] == ref["sha"]
    assert res["review"]["findings"] == [FINDING]
    payload = json.dumps(sent)
    assert "private" not in payload and folder.name not in payload and path.stem not in payload
    assert payload.count("data:image/png;base64,") == 1
    path.write_bytes(b"different")
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, req, model)
    assert len(sent) == 1


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires browser")
def test_only_visible_clipped_text_and_obscured_buttons_are_hinted() -> None:
    plan = Tour(origin="http://127.0.0.1", pages=["/"], pixels=True)
    template = """<style>
    span {display:block;width:80px;overflow:hidden;white-space:nowrap}
    button{position:absolute;top:150px;left:20px;width:120px;height:50px}
    </style><span style="text-overflow:ellipsis">Expected ellipsis</span>
    <span style="display:none">Not visible</span>
    <span data-private>Private data here</span>
    <span style="width:WIDTHpx">Public sample label</span>
    <button>One</button><button style="left:LEFTpx">Two</button>"""
    for width, left, expected in ((400, 220, []), (60, 40, ["clipping", "overlap"])):
        html = template.replace("WIDTH", str(width)).replace("LEFT", str(left))
        runs, _ = asyncio.run(run_tour(plan, {"/": html}))
        hints = runs[0]["nodes"][0]["state"]["visual_hints_v1"]
        assert [r[0] for r in hints] == expected
        assert "Public" not in json.dumps(hints)


def test_uncertainty_is_not_a_clean_run() -> None:
    assert ui_vision.visual_review('{"status":"uncertain","findings":[]}')["status"] == "uncertain"


def test_image_metadata_rejects_a_mismatched_record(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(ui_client, "image_for", lambda *args: "preview")
    monkeypatch.setattr(ui_client, "archived", lambda *args: {"report": {"runs": []}})
    with pytest.raises(ValueError):
        ui_client.dispatch(
            tmp_path, dict(action="image", hints=True, ticket="a" * 32, key="k", sha="x")
        )
