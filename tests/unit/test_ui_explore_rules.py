"""No network calls or live model configuration."""

import hashlib
import json

import pytest
from testos_cli import explorer_choice as choices
from testos_gui.tour import Probe, ResourcePin, Tour
from testos_gui.view_context import ViewContext, view_suffix
from testos_kernel.ui_explore import describe, window


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tour(**opts):
    return Tour(
        origin="http://127.0.0.1:8174", pages=["/"], explore="state-v1", discover=True, **opts
    )


def test_view_query_scope(monkeypatch):
    env = "TESTOS_PUBLIC_VIEW_QUERY"
    monkeypatch.delenv(env, raising=False)
    pin = sha(b"mode=compact")
    base = dict(control_context=True, view_context=True, data_revision="v1")
    assert {"view_context", "view_query_sha256", "view_guard"}.isdisjoint(tour().model_dump())
    for extra in (
        dict(view_query_sha256=pin),
        dict(view_context=True, control_context=True),
        dict(view_context=True, data_revision="v1"),
        dict(**base, view_guard=pin),
        dict(**base, views=["desktop", "mobile"]),
        dict(**base, assets=["/other"]),
    ):
        with pytest.raises(ValueError):
            tour(**extra)
    plan = tour(**base, view_query_sha256=pin)
    for query in ("", "mode=full"):
        if query:
            monkeypatch.setenv(env, query)
        with pytest.raises(ValueError):
            Probe(plan, "/", None, None)
    for query in ("k=a&mode=x", "mode=%20", "token=public", "mode=a#b", "mode=x/y"):
        monkeypatch.setenv(env, query)
        with pytest.raises(ValueError):
            view_suffix(sha(query.encode()))
    monkeypatch.setenv(env, "mode=compact")
    probe = Probe(plan, "/", None, None)
    url = plan.origin + "/?mode=compact"
    assert probe.allowed(url, True, "document")
    assert not Probe(tour(), "/", None, None).allowed(url, True, "document")
    assert not probe.allowed(url, False, "document")
    assert not probe.allowed(url, True, "script")
    for other in ("/", "/other?mode=compact", "/?mode=full", "/?mode=compact&n=1"):
        assert not probe.allowed(plan.origin + other, True, "document")
    assert "mode=compact" not in plan.model_dump_json()


def test_view_context_rejects_impossible_or_identifying_fields():
    column = dict(index=0, columns=2, cells=1, blank=0)
    item = dict(index=1, options=1, selected=0, empty_peers=0)
    valid = ViewContext.model_validate(dict(columns=[column], lists=[item]))
    assert valid.clue("multi", 1) == dict(options=1, selected=0, empty_peers=0)
    assert not valid.clue("icon_menu", 1)
    for invalid in (
        dict(columns=[column, column]),
        dict(lists=[item, item]),
        dict(columns=[dict(column, blank=2)]),
        dict(columns=[dict(column, label="private")]),
        dict(lists=[dict(item, selected=2)]),
        dict(lists=[dict(item, empty_peers=1)]),
        dict(lists=[dict(item, options=True)]),
    ):
        with pytest.raises(ValueError):
            ViewContext.model_validate({**valid.model_dump(), **invalid})


def test_exact_resources_preserve_legacy_scope():
    assert {"resource_pins", "guard"}.isdisjoint(tour().model_dump())
    pins = [
        ResourcePin(path="/translations/", kind="script", sha256=sha(b"ok")),
        ResourcePin(
            path="/a.css", kind="stylesheet", query_sha256=sha(b"aa33dd"), sha256=sha(b"css")
        ),
    ]
    p = tour(resource_pins=pins)
    probe = Probe(p, "/", None, None)
    assert probe.allowed(p.origin + "/translations/", False, "script")
    assert probe.allowed(p.origin + "/a.css?aa33dd", False, "stylesheet")
    assert pins[0].accepts("text/javascript; charset=UTF-8", b"ok")
    assert not pins[0].accepts("text/html", b"ok")
    assert not pins[1].accepts("text/css", b"other")
    assert not probe.allowed(p.origin + "/translations/", False, "xhr")
    assert not probe.allowed(p.origin + "/translations/?", False, "script")
    assert not probe.allowed(p.origin + "0/translations/", False, "script")
    assert not probe.allowed(p.origin + "/a.css?aa33dd", False, "script")
    for extra in ("", "?abcdda", "?aa33dd&n=1", "?aa33dd#x", "?AA33DD", "?name=value"):
        assert not probe.allowed(p.origin + "/a.css" + extra, False, "stylesheet")
    with pytest.raises(ValueError):
        tour(resource_pins=pins, assets=["/a.css"])
    with pytest.raises(ValueError):
        tour(resource_pins=pins + pins)
    with pytest.raises(ValueError):
        tour(guard="0" * 64)
    with pytest.raises(ValueError):
        tour(resource_pins=[pins[0].model_copy(update={"path": "/../invalid"})])


def action(i, kind="text", page=0, required=False):
    return dict(
        id=f"c{i}", kind=kind, ordinal=i, page=page, required=required, op={"path": "private"}
    )


MODEL = dict(url="https://model.invalid", model="fake", secret="")


def test_only_bounded_anonymous_decisions(monkeypatch):
    history = [dict(action(1, "select"), result="PASS")]
    offered = [action(2), action(3, "date", required=True)]
    sent = []

    def send(_base, _provider, body, _headers):
        sent.append(json.loads(body["messages"][1]["content"]))
        return '{"action":"c3"}'

    monkeypatch.setattr(choices, "_request", send)
    assert choices.decide("forms", offered, history, MODEL) == "c3"
    assert "private" not in json.dumps(sent)
    assert sent[0]["checked"] == [dict(id="c1", type="select", required=False, state="restored")]
    assert sent[0]["available"][1] == dict(id="c3", type="date", required=True)
    assert choices.decide("forms", offered, [dict(history[0], result="FAIL")], MODEL) == "stop"
    for invalid in [
        [action(1)],
        [action(2, "button")],
        [action(2, "upload")],
        [dict(action(3), id="private")],
        [action(i + 2) for i in range(11)],
    ]:
        with pytest.raises(ValueError):
            choices.decide("forms", invalid, history, MODEL)
    with pytest.raises(ValueError):
        choices.config(MODEL, 7)
    assert len(sent) == 1


@pytest.mark.parametrize(
    "reply",
    [
        '{"action":"c9"}',
        '{"action":"c1","url":"z"}',
        '{"action":"c2","action":"c1"}',
        "{}",
        "[]",
        "no",
    ],
)
def test_invalid_model_never_falls_back(monkeypatch, reply):
    monkeypatch.setattr(choices, "_request", lambda *_: reply)
    with pytest.raises(ValueError):
        choices.decide("mixed", [action(1)], [], MODEL)


def test_page_hints_and_rank_are_derived_from_observations():
    surface = dict(controls=3, visible=3, disabled=0, state="0" * 64, structure="a" * 64)
    state = dict(
        total=3,
        surface=surface,
        inventory=dict(forms=1, menus=1, tables=2),
        fields=[[1, 0, True], [2, 0, False]],
    )
    run = dict(
        nodes=[dict(page=0, state=state)], edges=[{"from": 0, "to": 1}, {"from": 0, "to": -1}]
    )
    p = describe(run)[0]
    assert p["destinations"] == [1] and p["hints"] == ["form", "table", "navigation"]
    assert p["groups"] == [dict(form=0, fields=[1, 2], required=[1])]
    state["fields"][0][2] = "unsafe"
    with pytest.raises(ValueError):
        describe(run)
    offered = [action(1), action(2, "date", required=True), action(3, "checkbox", 1)]
    assert window(offered, [])[0]["id"] == "c2"
    assert window(offered, [offered[1]])[0]["id"] == "c3"
    assert window([action(11)], [action(i + 1) for i in range(10)]) == []


def test_issue_can_reach_agent_without_bypassing_budget_or_history():
    flagged = dict(action(12), label_guard=True)
    controls = [action(i) for i in range(1, 12)] + [flagged]
    assert window(controls, []) == [*controls[:9], flagged]
    assert flagged not in window(controls, [flagged])
    assert not window(controls, controls[:10])


def test_repeats_do_not_inflate_coverage_or_erase_a_failure():
    from testos_kernel.ui_explore import coverage

    run = dict(nodes=[dict(page=0, state=dict(total=4))])
    draft = dict(
        actions=[action(1), action(2), action(3)],
        excluded=[dict(page=0, ordinals=[0], reason="private")],
    )
    failed = dict(history=[dict(id="c1", operated=True, result="FAIL")])
    repeated = dict(
        history=[
            dict(id="c1", operated=True, result="PASS"),
            dict(id="c2", operated=False, result="UNTESTED"),
        ]
    )
    result = coverage(run, [(draft, failed), (draft, repeated)])
    assert result["verified"] == 1 and result["failed"] == 1 and result["unverified"] == 3
    assert {x["reason"] for x in result["unresolved"]} == {
        "private",
        "missing_evidence",
        "not_selected",
    }


def test_gap_review_never_guesses_from_live_ordinals_or_legacy_evidence():
    from testos_kernel.ui_explore import coverage

    hints = [dict(reason="hidden", barrier="untrusted"), dict(reason="hidden")]
    run = dict(nodes=[dict(page=0, state=dict(total=2, affordances=hints))])
    draft = dict(actions=[], excluded=[dict(page=0, ordinals=[0, 1], reason="hidden")])
    event = dict(page=0, path="c1", trigger=2, depth=1, reason="revealed", target=0)
    report = dict(
        protocol="ui.paths/1",
        history=[],
        dependencies=[dict(event, original=None), dict(event, original=1)],
    )
    batches = [(draft, report)]
    plain = coverage(run, batches)
    detailed = coverage(run, batches, review_gaps=True)
    first, second = detailed.pop("gap_review")
    assert detailed == plain and plain["verified"] == 0
    assert first["barrier"] == second["barrier"] == "unknown"
    assert not first["observations"] and len(second["observations"]) == 1


def test_prerequisite_review_does_not_inherit_effects_or_hide_failures():
    from testos_kernel.ui_prerequisites import compare_prerequisites, review_commands

    def batch(status="PASS", shown=True):
        op = dict(kind="checkbox", ordinal=0, digest=sha(b"control"))
        rows = (
            [dict(path="c1", page=0, depth=1, original=1, reason="enabled", excluded="form_action")]
            if shown
            else []
        )
        return (
            dict(goal="paths", actions=[dict(id="c1", page=0, op=op, chain=[])]),
            dict(
                history=[dict(id="c1", result=status, recovered=True, operated=True)],
                observed_only=rows,
                dependencies=[],
            ),
        )

    run = dict(nodes=[dict(page=0, state=dict(surface="same"))])
    changed = dict(nodes=[dict(page=0, state=dict(surface="new"))])
    prior = [batch()]
    for current, batches, expected in [
        (run, [batch()], "repeated"),
        (run, [batch(), batch("UNTESTED")], "incomplete"),
        (run, [batch(), batch(shown=False)], "inconsistent"),
        (run, [], "not_replayed"),
        (changed, [batch()], "inventory_changed"),
    ]:
        result = compare_prerequisites(run, prior, current, batches)
        assert result["triggers"][0]["status"] == expected
        assert result["review_required"] == int(expected != "repeated")
    commands = review_commands(
        [
            dict(
                page=0,
                ordinal=i,
                reason="disabled",
                context=dict(form_command=True, empty_lists=1),
                next_review="require_write_scope_and_oracle",
                observations=[dict(change="enabled", batch=1, path="c2", depth=1)]
                if i == 1
                else [],
            )
            for i in (1, 2)
        ]
    )
    assert [item["enabling_observed"] for item in commands] == [True, False]
    assert commands[0]["enabling_paths"] == [dict(batch=1, path="c2", depth=1)]
    assert not commands[1]["enabling_paths"]
    assert all(item["next_review"] == "require_write_scope_and_oracle" for item in commands)


def test_control_context_is_explicit_and_bounded():
    from testos_kernel.ui_explore import control_context

    base = dict(origin="http://127.0.0.1:9123", pages=["/"], discover=True, explore="state-v1")
    assert "control_context" not in Tour(**base).model_dump()
    assert Tour(**base, control_context=True).model_dump()["control_context"] is True
    with pytest.raises(ValueError):
        Tour(**dict(base, discover=False), control_context=True)
    for value in ([1, 1], [True], [-1], [2], ["private"], "secret"):
        hint = dict(reason="hidden", context=dict(form_command=False, controllers=value))
        with pytest.raises(ValueError):
            control_context(hint, 2)
    hint = dict(reason="disabled", context=dict(form_command=True, label="private"))
    assert control_context(hint, 2) == dict(form_command=True)


def test_generated_constraints_use_actual_grid_and_reject_unknown_formats():
    from testos_gui.native_cases import format_cases, stepped_cases

    points = stepped_cases("-1.25", "1.00", "0.50")
    assert ("last", "0.75", 0) in points
    assert ("off_grid_max", "1", 5) in points
    assert ("off_grid", "0.125", 5) in stepped_cases("0", "1", "0.25")
    assert format_cases(r"[A-Z]{2}\d{4}", -1, 6)[0] == ("format", "MM4444", 0)
    for pattern in (".*", "[a-z]+", "a{2}", "[0-9]{999}", "[0-9]{0}", "[A-Z]{5}[a-z]{99}"):
        with pytest.raises(ValueError):
            format_cases(pattern, -1, -1)
    with pytest.raises(ValueError):
        format_cases(r"\d{5}", 1, 3)
    for limits in [("0", "2", "0"), ("0", "1", "any"), ("8", "5", "1")]:
        with pytest.raises(ValueError):
            stepped_cases(*limits)
