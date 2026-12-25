"""Local browser controls must be explicitly selected, bound and recoverable."""

import asyncio
import json
import os
from typing import Any

import pytest
from testos_cli.ui_client import identity, prepare
from testos_cli.ui_report import render
from testos_gui.tour import Tour, run_tour
from testos_kernel.ui_review import review

browser = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires browser"
)
BASE = "http://127.0.0.1"
Row = dict[str, Any]
CLICK = {
    "path": "/",
    "test_id": "button-0",
    "ordinal": 0,
    "digest": "0" * 64,
    "kind": "button",
    "expect": "disabled",
    "repeat": 2,
}


@pytest.mark.parametrize(
    "patch",
    [
        {"repeat": 0},
        {"repeat": 6},
        {"repeat": True},
        {"kind": "password"},
        {"ordinal": 1},
        {"cents": -1},
        {"expect": "restore"},
        {"value": "arbitrary"},
        {"digest": "unknown"},
        {"path": "/other"},
        {"script": "no"},
    ],
)
def test_reject_unapproved_operation(patch: Row) -> None:
    with pytest.raises(ValueError):
        Tour.model_validate(dict(origin=BASE, pages=["/"], toggles=[{**CLICK, **patch}]))


def test_discovery_reuses_scope_without_actions() -> None:
    req = dict(url=BASE, pages=["/more"], assets=["/app.js"], toggles=[CLICK])
    passive, _ = prepare(dict(req, action="discover"))
    assert passive.pages == ["/", "/more"] and passive.assets == ["/app.js"] and not passive.toggles
    plan, _ = prepare(req)
    changed, _ = prepare(dict(req, toggles=[dict(CLICK, cents=100002)]))
    assert len({identity(t, False) for t in (plan, changed, passive)}) == 3
    with pytest.raises(ValueError):
        prepare(
            dict(
                req,
                toggles=[dict(CLICK, ordinal=i, test_id=f"button-{i}", repeat=5) for i in range(3)],
            )
        )


def observe(html: str, actions: list[Row] | None = None) -> tuple[Row, Row]:
    plan, _ = prepare(dict(url=BASE, toggles=actions or []))
    runs, _ = asyncio.run(run_tour(plan, {"/": html}))
    data = review(runs, 1)
    data["runs"] = runs
    return runs[0]["nodes"][0]["state"], data


def choices(html: str) -> list[Row]:
    state, data = observe(html)
    assert data["coverage"]["operated"] == 0
    return [json.loads(t) for t in state["candidates"]]


@browser
def test_form_filtering_privacy_validity_and_recovery() -> None:
    html = """<form><input required><input type=email required><textarea></textarea>
    <input type=checkbox><select><option>a</option><option>b</option></select>
    <input type=password><input value=private-value><input hidden><input readonly>
    <input autocomplete=one-time-code><input type=file><button>Submit</button>
    <button type=button>Extra</button></form><div data-private><input></div>"""
    actions = choices(html)
    assert [a["kind"] for a in actions] == ["text", "email", "textarea", "checkbox", "select"]
    state, data = observe(html, actions)
    assert state["fresh_state"] and data["coverage"]["verified"] == 5
    assert all(c["actual"]["restored"] and c["result"] == "PASS" for c in state["checks"])
    assert state["checks"][1]["actual"]["required_empty"]
    assert "private-value" not in json.dumps(data) and "testos@example" not in json.dumps(data)


@browser
def test_cart_order_first_failure_and_replay() -> None:
    html = """<button onclick="out.textContent=++n===2?'$1,000.02':'$500.01';
        this.disabled=n===2;pay.disabled=false">Add</button><output id=out></output>
        <button disabled id=pay onclick="this.disabled=true">Checkout</button>
        <script>let n=0</script>"""
    buy, pay = choices(html)
    actions = [dict(buy, repeat=2, expect="disabled", cents=100002), dict(pay, expect="disabled")]
    state, failed = observe(html.replace("disabled=n===2", "disabled=n===3"), actions)
    assert [c["result"] for c in state["checks"]] == ["FAIL", "UNTESTED"]
    assert state["fresh_state"] and failed["status"] == "REVIEW"
    assert [f["rule"] for f in failed["findings"]] == ["UI-017"]
    assert "1000.02" in render(failed)
    state, data = observe(html, actions)
    assert state["fresh_state"] and data["coverage"]["verified"] == 2
    assert data["status"] == "OBSERVED" and state["checks"][0]["actual"]["amount_visible"]
    _, wrong = observe(html, [dict(actions[0], cents=100003)])
    assert wrong["coverage"]["failed"] == 1
    _, changed = observe(html.replace("Add", "Changed"), actions)
    assert changed["status"] == "INCOMPLETE" and changed["coverage"]["operated"] == 0
    assert changed["gaps"][0]["reason"] == "control_changed"


@browser
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_network_attempt_stops_remaining_steps(method: str) -> None:
    html = f"""<button onclick="fetch('/api',{{method:'{method}'}});this.disabled=true">
        Save</button><input required>"""
    state, data = observe(html, choices(html))
    assert data["status"] == "INCOMPLETE" and not data["coverage"]["verified"]
    assert [c["result"] for c in state["checks"]] == ["UNTESTED", "UNTESTED"]
    assert not state["checks"][1]["executed"]
    assert any(g["reason"].startswith("blocked_") for g in data["gaps"])


@browser
def test_changed_fresh_state_invalidates_a_successful_field_check() -> None:
    html = "<input><p id=stamp></p><script>stamp.textContent=crypto.randomUUID()</script>"
    state, data = observe(html, choices(html))
    assert not state["fresh_state"] and state["checks"][0]["executed"]
    assert state["checks"][0]["result"] == "UNTESTED"
    assert not data["coverage"]["verified"] and data["status"] == "INCOMPLETE"
    assert any(g["reason"] == "restore_failed" for g in data["gaps"])


@browser
def test_field_rejection_is_distinct_from_a_toggle_failure() -> None:
    html = """<input required oninput="this.setCustomValidity(this.value?'rejected':'')">"""
    state, data = observe(html, choices(html))
    assert state["checks"][0]["actual"]["valid"] is False
    assert state["checks"][0]["actual"]["restored"]
    assert [f["rule"] for f in data["findings"]] == ["UI-016"]


def test_new_ui_rule_ids_are_bounded() -> None:
    from testos_api.ai_routes import UIObservation

    def observation(rule: str) -> UIObservation:
        return UIObservation(rule=rule, engine="chromium", view="desktop", theme="light", value=1)

    for rule in ("UI-016", "UI-017"):
        assert observation(rule).rule == rule
    with pytest.raises(ValueError):
        observation("UI-018")


@browser
def test_same_result_contract_across_domains() -> None:
    for domain, start, end, relation, threshold in [
        ("capacity", "8", "7", "delta", "-1"),
        ("distance", "0", "1.25", "equals", "1.25"),
        ("temperature", "-5", "-3", "increase", None),
        ("status", "idle", "ready", "changed", None),
    ]:
        html = f"""<h1>{domain}</h1><output id="answer">{start}</output>
          <button onclick="answer.textContent='{end}'">Update</button>"""
        state, _ = observe(html)
        ref = state["results"][0]
        watch = dict(slot=ref["slot"], digest=ref["digest"], relation=relation, value=threshold)
        op = dict(json.loads(state["candidates"][0]), watch=watch)
        result, data = observe(html, [op])
        assert data["status"] == "OBSERVED" and result["checks"][0]["actual"]["matched"]
        assert data["coverage"]["verified"] == 1
        if domain == "capacity":
            other = html.replace("answer.textContent", "elsewhere.textContent")
            _, wrong = observe(other + '<p id="elsewhere">0</p>', [op])
            assert wrong["coverage"]["failed"] == 1
            _, missing = observe(html.replace('id="answer"', 'id="different"'), [op])
            assert missing["status"] == "INCOMPLETE" and missing["coverage"]["operated"] == 0
            _, ambiguous = observe(html.replace("='7'", "='7 / 8'"), [op])
            assert ambiguous["status"] == "INCOMPLETE" and not ambiguous["coverage"]["verified"]


def test_result_schema_binds_expected_scope() -> None:
    from testos_gui.observations import Watch, compare

    goal = Watch(slot=0, digest="a"*64, relation="equals", value="10")
    assert compare(goal,"10","10.00") is False
    assert compare(goal,"9","10") is True
    assert compare(goal,"10 or 20","10") is None
    watch = dict(slot=0, digest="b" * 64, relation="delta", value="-1")
    plan, _ = prepare(dict(url=BASE, toggles=[dict(CLICK, watch=watch)]))
    other, _ = prepare(dict(url=BASE, toggles=[dict(CLICK, watch=dict(watch, value="1"))]))
    assert identity(plan, False) != identity(other, False)
    assert Tour.model_validate_json(plan.model_dump_json()) == plan
    invalid: list[Row] = [
        dict(slot=True),
        dict(value="0"),
        dict(relation="other"),
        dict(selector="#id"),
        dict(value="1/2"),
        dict(value="NaN"),
    ]
    for patch in invalid:
        with pytest.raises(ValueError):
            prepare(dict(url=BASE, toggles=[dict(CLICK, watch={**watch, **patch})]))


def test_planner_suggests_indices_only(tmp_path: Any, monkeypatch: Any) -> None:
    from testos_cli import ui_vision

    controls = [
        dict(page=0, type="text", disabled=False),
        dict(page=0, type="button", disabled=False),
    ]
    model = dict(url="http://127.0.0.1", model="isolated", secret="")
    req = dict(action="flow_provider", prompt="Check the form", controls=controls)
    info = ui_vision.vision(tmp_path, req, model)
    plan = dict(req, action="flow_plan", approved=info["digest"])
    answers = iter(
        [
            '{"order":[0,1]}',
            '{"order":[2]}',
            '{"order":[1,1]}',
            '{"order":[0],"approved":true}',
            '{"order":[true]}',
        ]
    )
    monkeypatch.setattr(ui_vision, "_request", lambda *args: next(answers))
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, dict(plan, controls=controls[::-1]), model)
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, dict(req, controls=[dict(controls[0], url=BASE)]), model)
    assert ui_vision.vision(tmp_path, plan, model)["order"] == [0, 1]
    for _ in range(4):
        with pytest.raises(ValueError):
            ui_vision.vision(tmp_path, plan, model)


@pytest.mark.parametrize(
    ("second_page", "disabled", "order", "blocked"),
    [
        (0, False, [0, 1], "ambiguous"),
        (0, True, [0, 2], "disabled"),
        (0, True, [0, 1], None),
        (1, False, [0, 1], None),
        (0, False, [], None),
    ],
)
def test_anonymous_planner_contract(
    tmp_path: Any, monkeypatch: Any, second_page: int, disabled: bool,
    order: list[int], blocked: str | None,
) -> None:
    from testos_cli import ui_vision

    controls = [
        dict(page=0, type="checkbox", disabled=False),
        dict(page=0, type="button", disabled=False),
        dict(page=second_page, type="button", disabled=disabled),
    ]
    model = dict(url="https://api.deepseek.com", model="isolated", secret="")
    req = dict(action="flow_provider", prompt="Check availability", controls=controls)
    calls = []

    def respond(base: str, provider: Row, body: Row, headers: Row) -> str:
        calls.append(1)
        assert body["response_format"] == {"type": "json_object"}
        assert body["thinking"] == {"type": "disabled"}
        system, user = body["messages"]
        assert "json" in system["content"].lower()
        assert "independently without buttons" in system["content"]
        assert json.loads(user["content"]) == {"goal": req["prompt"], "controls": controls}
        return json.dumps({"order": order})

    monkeypatch.setattr(ui_vision, "_request", respond)
    digest = ui_vision.vision(tmp_path, req, model)["digest"]
    plan = dict(req, action="flow_plan", approved=digest)
    with pytest.raises(ValueError):
        ui_vision.vision(tmp_path, dict(plan, prompt="Another goal"), model)
    assert not calls
    draft = ui_vision.vision(tmp_path, plan, model)
    assert draft["digest"] == digest
    assert draft["order"] == ([] if blocked else order)
    assert draft.get("blocked") == blocked
    assert len(calls) == 1
