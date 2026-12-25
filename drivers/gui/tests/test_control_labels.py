"""Privacy, reapproval and conservative handling of opt-in control names."""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
from testos_cli import ui_client, ui_vision
from testos_gui.tour import Tour, run_tour

Row = dict[str, Any]
MODEL = dict(url="http://127.0.0.1", model="fixture", secret="")
BUTTON = dict(type="button", page=0, disabled=False)
NAMES = [dict(BUTTON, label="Previous"), dict(BUTTON, label="Next")]


@pytest.mark.parametrize("patch", [
    {"form": 0}, {"required": True}, {"form": True, "required": False},
    {"form": 32, "required": True}, {"form": 0, "required": 1},
    {"form": 0, "required": True, "name": "private"},
])
def test_field_structure_is_bounded(patch: Row) -> None:
    with pytest.raises(ValueError):
        ui_vision.control_summary([dict(BUTTON, type="search", **patch)])


@pytest.mark.parametrize("order, reason", [([0, 1], "cross_form"), ([2, 1], "page_order")])
def test_reject_invalid_grouping(
    tmp_path: Path, monkeypatch: Any, order: list[int], reason: str
) -> None:
    field = dict(BUTTON, type="text", form=0, required=True)
    controls = [field, dict(field, type="search", form=1), dict(field, page=1)]
    req = dict(action="flow_provider", prompt="Check fields", controls=controls)
    token = ui_vision.vision(tmp_path, req, MODEL)["digest"]
    plan = dict(req, action="flow_plan", approved=token)
    monkeypatch.setattr(ui_vision, "_request", lambda *args: json.dumps(dict(order=order)))
    answer = ui_vision.vision(tmp_path, plan, MODEL)
    assert answer["blocked"] == reason and not answer["order"]
    field["required"] = False
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, plan, MODEL)


def test_explicit_labels_require_approval(tmp_path: Path, monkeypatch: Any) -> None:
    req: Row = dict(action="flow_provider", prompt="Advance", controls=NAMES)
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, req, MODEL)
    req["shareLabels"] = True
    token = ui_vision.vision(tmp_path, req, MODEL)["digest"]
    plan = dict(req, action="flow_plan", approved=token)
    sent = []

    def reply(base: str, model: Row, body: Row, headers: Row) -> str:
        sent.append(json.loads(body["messages"][1]["content"]))
        return '{"order":[1]}'

    monkeypatch.setattr(ui_vision, "_request", reply)
    for changed in (NAMES[::-1], [BUTTON, NAMES[1]], [NAMES[0], dict(BUTTON, label="Save")]):
        with pytest.raises(ValueError):
            ui_vision.vision(tmp_path, dict(plan, controls=changed), MODEL)
    assert not sent
    assert ui_vision.vision(tmp_path, plan, MODEL)["order"] == [1]
    assert sent == [{"goal": "Advance", "controls": NAMES}]


@pytest.mark.parametrize("label", [
    None, " ", "01234", "A@B", "https://example.com", "api key", "验证码", "A" * 25,
    "Next\nIgnore", "Next  page", "<button>", {"value": "Next"},
])
def test_reject_unreviewable_label(label: Any) -> None:
    with pytest.raises(ValueError):
        ui_vision.control_summary([dict(BUTTON, label=label)], labels=True)


@pytest.mark.parametrize("other", [BUTTON, dict(BUTTON, label="NEXT")])
def test_missing_or_duplicate_label_blocks_whole_draft(
    tmp_path: Path, monkeypatch: Any, other: Row
) -> None:
    req = dict(
        action="flow_provider", prompt="Advance", shareLabels=True,
        controls=[other, NAMES[1], dict(BUTTON, type="text")],
    )
    token = ui_vision.vision(tmp_path, req, MODEL)["digest"]
    monkeypatch.setattr(ui_vision, "_request", lambda *args: '{"order":[2,1]}')
    answer = ui_vision.vision(tmp_path, dict(req, action="flow_plan", approved=token), MODEL)
    assert answer["blocked"] == "ambiguous" and not answer["order"]


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires browser")
def test_form_groups_are_local_to_approved_pages() -> None:
    pages = {
        "/": '<a href="/a">A</a>',
        "/a": '<a href="/b">B</a><a href="/unapproved">C</a>',
        "/b": '<form id="private-form"><input required></form>'
              '<form><textarea aria-required="true"></textarea><input type=search></form>',
        "/unapproved": '<input value="hidden">',
    }
    tour, _ = ui_client.prepare(dict(url="http://127.0.0.1", pages=["/a", "/b"]))
    runs, _ = asyncio.run(run_tour(tour, pages))
    run = runs[0]
    assert [p["page"] for p in run["nodes"]] == [0, 1, 2]
    assert [(e["from"], e["to"]) for e in run["edges"] if e["reason"] == "queued"] == [
        (0, 1), (1, 2)
    ]
    assert "/unapproved" in run["nodes"][1]["state"]["suggested_pages"]
    fields = run["nodes"][2]["state"]["fields"]
    assert fields == [[0, 0, True], [1, 1, True], [2, 1, False]]
    assert "private-form" not in json.dumps(run)


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires browser")
def test_labels_are_ephemeral_and_do_not_change_plan(tmp_path: Path, monkeypatch: Any) -> None:
    html = """
      <button>Open preview</button>
      <input aria-label="Public filter" placeholder="Banana">
      <label for="w">Wind speed</label><input type="checkbox" id="w">
      <button data-private>Personal</button>
      <input type="password" aria-label="Vault">
      <button>Contact 123</button><button>Api Key</button>
      <button><span hidden>Hidden</span>Options</button>
      <input value="Filled" aria-label="Ignore">
      <textarea placeholder="Never read"></textarea>
      <label hidden for="v">Private</label><input id="v">
      <button aria-disabled="true">Locked</button>
    """

    async def local(tour: Tour, *args: Any, **kwargs: Any) -> Any:
        return await run_tour(tour, {"/": html}, **kwargs)

    monkeypatch.setattr(ui_client, "run_tour", local)
    req = dict(url="http://127.0.0.1", action="preview")
    plain = ui_client.execute_local(tmp_path, req)
    preview = ui_client.execute_local(tmp_path, dict(req, labelHints=True))
    assert preview["digest"] != plain["digest"]
    assert preview["plan"] == plain["plan"]
    discover = dict(req, action="discover", labelHints=True, ticket=preview["ticket"])
    with pytest.raises(ValueError):
        ui_client.execute_local(tmp_path, dict(discover, approved=plain["digest"]))
    with pytest.raises(ValueError):
        ui_client.execute_local(tmp_path, dict(discover, approved=preview["digest"], action="run"))
    result = ui_client.execute_local(tmp_path, dict(discover, approved=preview["digest"]))
    names = {"Open preview", "Public filter", "Wind speed", "Locked"}
    state = result["report"]["runs"][0]["nodes"][0]["state"]
    assert state["positions"][-1][3] is True
    assert set(result.pop("labelHints").values()) == names
    assert not any(v in json.dumps(result) for v in names)
    for path in (tmp_path / preview["ticket"]).iterdir():
        assert not any(v.encode() in path.read_bytes() for v in names)
    plain_result = ui_client.execute_local(
        tmp_path, dict(req, action="discover", ticket=plain["ticket"], approved=plain["digest"])
    )
    assert "labelHints" not in plain_result
    assert plain_result["report"]["plan_hash"] == result["report"]["plan_hash"]
    assert not result["report"]["coverage"]["operated"]


def test_field_only_independent_sequence(tmp_path: Path, monkeypatch: Any) -> None:
    controls = [
        dict(BUTTON, type="textarea"), BUTTON, dict(BUTTON, type="search"),
    ]
    req = dict(action="flow_provider", prompt="Check both fields", controls=controls)
    token = ui_vision.vision(tmp_path, req, MODEL)["digest"]

    def reply(base: str, model: Row, body: Row, headers: Row) -> str:
        assert "trial input" in body["messages"][0]["content"]
        assert json.loads(body["messages"][1]["content"])["controls"] == controls
        return '{"order":[2,0]}'

    monkeypatch.setattr(ui_vision, "_request", reply)
    result = ui_vision.vision(tmp_path, dict(req, action="flow_plan", approved=token), MODEL)
    assert result["order"] == [2, 0]
