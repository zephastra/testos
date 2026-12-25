"""State-map acceptance on isolated browser fixtures. No credentials or customer network."""

import asyncio
import json
import os
from typing import Any

import pytest
from testos_gui.tour import Tour, run_tour
from testos_kernel.ui_review import review

browser = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires browser"
)

PAGES = {
    "/": """<main><a href="/tabs">A</a><a href="/media">B</a>
        <form><input type=number required min=-1 max=4>
        <input minlength=3 maxlength=7 required><input type=password>
        <button>PRIVATE_LABEL</button></form></main>""",
    "/tabs": """<main><div role=tablist><button role=tab aria-selected=true>First</button>
        <button role=tab aria-selected=false>Second</button></div></main>
        <script>for(const el of document.querySelectorAll('button'))el.onclick=()=>{
        for(const t of document.querySelectorAll('button'))t.setAttribute('aria-selected',el===t)
        }</script>""",
    "/media": """<main><input type=range min=1 max=8 value=4></main>""",
}


def mapped(**changes: Any) -> Tour:
    return Tour.model_validate(
        dict(
            dict(
                origin="http://127.0.0.1",
                pages=list(PAGES),
                discover=True,
                explore="state-v1",
                max_pages=128,
            ),
            **changes,
        )
    )


def observe(plan: Tour, pages: dict[str, str]) -> dict[str, Any]:
    runs, _ = asyncio.run(run_tour(plan, pages))
    return {**review(runs, len(plan.pages)), "runs": runs}


def choices(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        json.loads(candidate)
        for page in data["runs"][0]["nodes"]
        for candidate in page["state"]["candidates"]
    ]


def test_legacy_identity_and_resource_limits() -> None:
    legacy = Tour(origin="http://127.0.0.1", pages=["/"])
    assert {"runtime", "explore"}.isdisjoint(legacy.model_dump())
    invalid: list[dict[str, Any]] = [
        dict(explore=None),
        dict(max_pages=129),
        dict(depth=11),
        dict(pages=["/"] * 129),
        dict(pages=["/", "/?private"]),
        dict(pages=[f"/page{n}" for n in range(21)], themes=["dark", "light"]),
    ]
    for changes in invalid:
        with pytest.raises(ValueError):
            mapped(**changes)


@browser
def test_cross_domain_and_original_failure() -> None:
    first = observe(mapped(), PAGES)
    assert first["status"] == "OBSERVED", first["gaps"]
    actions = choices(first)
    assert [a["kind"] for a in actions] == ["number", "length", "tab", "range"]
    assert "PRIVATE_LABEL" not in json.dumps(first)
    assert first["coverage"]["verified"] == 0
    plan = mapped(toggles=actions)
    broken = dict(PAGES)
    broken["/tabs"] = PAGES["/tabs"].split("<script>")[0]
    broken["/media"] = PAGES["/media"].replace("type=range", 'type=range oninput="this.value=4"')
    bad = observe(plan, broken)
    assert bad["coverage"]["failed"] == 2, (bad["gaps"], bad["cases"])
    clean = observe(plan, PAGES)
    assert clean["status"] == "OBSERVED", (clean["gaps"], clean["cases"])
    assert clean["coverage"]["verified"] == 4
    graph = clean["state_map"]
    assert graph["counts"]["transitions"] == 4
    assert graph["counts"]["unverified"] == 5
    for row in graph["profiles"][0]["pages"]:
        for edge in row["transitions"]:
            assert edge["observed"] != edge["before"] == edge["after"]
    changed = dict(PAGES)
    changed["/"] = PAGES["/"].replace("max=4", "max=5")
    result = observe(plan, changed)
    assert result["status"] == "INCOMPLETE"
    assert result["runs"][0]["nodes"][0]["actions_executed"] == 0


@browser
def test_large_map_and_unapproved_links() -> None:
    paths = ["/"] + [f"/p{i}" for i in range(1, 101)]
    pages = {p: "<main><button disabled>Skip</button></main>" for p in paths}
    pages["/"] = (
        "<main>"
        + " ".join(f'<a href="{p}">Link</a>' for p in paths[1:])
        + ('<a href="/outside">X</a><a href="/p1">Again</a></main>')
    )
    result = observe(mapped(pages=paths), pages)
    assert result["coverage"]["loaded"] == 101, result["gaps"]
    assert result["coverage"]["verified"] == 0
    assert result["state_map"]["counts"]["outside"] == 1
    assert result["state_map"]["counts"]["states"] == 101
    assert result["status"] == "OBSERVED", result["findings"]
    pages["/"] = pages["/"].replace("</a> <a", "</a><a")
    small = observe(mapped(pages=paths, max_pages=2), pages)
    assert any(f["rule"] == "UI-008" for f in small["findings"])
    assert len(small["gaps"]) == 99 and small["status"] == "INCOMPLETE"


@browser
def test_radio_and_temporal_controls_use_native_bounds_and_restore() -> None:
    from testos_cli.ui_map import propose

    pages = {
        "/": """<form>
    <input type=radio name=group checked value="hidden-option"><input type=radio name=group>
    <input type=date min=2024-02-29 max=2024-03-02 required>
    <input type=time min="08:00" max="17:00" required>
    <input type=date><input type=time>
    <input type=date value="2002-01-01"><input type=time step=5>
    <input type=radio name=unset><input type=radio name=unset>
    <input type=radio name=private checked data-private><input type=radio name=private>
    <input type=date data-private><input type=password></form>"""
    }
    plan = mapped(pages=["/"])
    discovery = observe(plan, pages)
    assert "hidden-option" not in json.dumps(discovery)
    assert [(c["kind"], c["ordinal"]) for c in choices(discovery)] == [
        ("radio", 1),
        ("date", 2),
        ("time", 3),
        ("date", 4),
        ("time", 5),
    ]
    draft, _ = propose(plan, discovery, "checks")
    inspected = observe(draft, pages)
    assert inspected["status"] == "OBSERVED", inspected["gaps"]
    assert inspected["coverage"]["verified"] == 5 and not inspected["coverage"]["failed"]
    checks = inspected["runs"][0]["nodes"][0]["state"]["checks"]
    assert all(c["before"] == c["after"] and c["observed"] != c["before"] for c in checks)
    for c in checks[1:3]:
        assert all(
            c["actual"][k]
            for k in (
                "case_under",
                "case_min",
                "case_max",
                "case_over",
                "restored",
                "required_empty",
            )
        )
    # Changing a group after approval must invalidate the old target.
    changed = observe(draft, {"/": pages["/"].replace("hidden-option", "another-option")})
    assert changed["status"] == "INCOMPLETE" and changed["coverage"]["operated"] == 0


@browser
def test_date_failure_is_preserved() -> None:
    from testos_cli.ui_map import propose

    plan = mapped(pages=["/"])
    pages = {"/": """<input type=date required oninput="if(this.value)this.value=''">"""}
    draft, _ = propose(plan, observe(plan, pages), "checks")
    data = observe(draft, pages)
    assert data["coverage"]["failed"] == 1 and any(x["rule"] == "UI-016" for x in data["findings"])
    assert data["status"] == "REVIEW"


def test_temporal_cases_skip_unrepresentable_or_wrapped_bounds() -> None:
    from testos_gui.surface import temporal_cases

    assert temporal_cases("date", "2024-02-29", "2024-03-01")[0][1] == "2024-02-28"
    assert [t[0] for t in temporal_cases("time", "00:00", "23:59")] == ["min", "max"]
    with pytest.raises(ValueError):
        temporal_cases("date", "2024-02-31", "")


@browser
def test_command_select_keeps_failure_and_reports_effect() -> None:
    from testos_cli.ui_map import propose
    from testos_cli.ui_report import render

    pages = {
        "/": """<select onchange="this.selectedIndex=0;document.body.append(
        document.createElement('input'))"><option>A</option><option>B</option></select>"""
    }
    plan = mapped(pages=["/"])
    draft, _ = propose(plan, observe(plan, pages), "checks")
    result = observe(draft, pages)
    check = result["runs"][0]["nodes"][0]["state"]["checks"][0]
    assert check["control_delta"] == 1 and check["result"] == "FAIL"
    assert "选择后控件数量变化 +1" in render(result)


def test_select_commands_are_separate_approved_plans() -> None:
    base = dict(
        kind="select", path="/", test_id="select-0", ordinal=0, digest="e" * 64, expect="command"
    )
    effect = dict(source="rule1", option="size", target="width", kind="number")
    op = dict(base, effect=effect)
    config = dict(pages=["/"], data_revision="v1", toggles=[op])
    assert mapped(**config).model_dump()["toggles"][0]["effect"] == effect
    for invalid in (
        dict(toggles=[base]),
        dict(toggles=[dict(op, expect="restore")]),
        dict(toggles=[dict(op, effect=dict(effect, target="password"))]),
        dict(toggles=[dict(op, effect=dict(effect, target="a[0]"))]),
        dict(toggles=[dict(op, repeat=2)]),
        dict(discover=False),
        dict(data_revision="unspecified"),
        dict(explore=None),
        dict(toggles=[op, dict(path="/", test_id="other")]),
    ):
        with pytest.raises(ValueError):
            mapped(**{**config, **invalid})


@browser
def test_command_needs_exact_enabled_effect_and_fresh_state() -> None:
    from testos_kernel.ui_map import check_observations

    entry = """<h1>Panel</h1><select><option value="">Add</option>
        <option value="size">Size</option></select>"""
    script = """<script>document.querySelector("select").onchange=function(){
        this.selectedIndex=0;
        this.insertAdjacentHTML("afterend",'%s');
    }</script>"""
    plan = mapped(pages=["/"], data_revision="mock1")
    base = choices(observe(plan, {"/": entry}))[0]
    effect = dict(source="panel_rule", option="size", target="width", kind="number")
    op = dict(base, expect="command", effect=effect)
    approved = Tour.model_validate(dict(plan.model_dump(), toggles=[op]))
    added = "<input name=width type=number>"
    for html, outcome in (
        (entry + script % added, "PASS"),
        (entry + script % "<input name=height type=number>", "FAIL"),
        (entry + script % "<input name=width type=text>", "FAIL"),
        (entry + script % "<input name=width type=number disabled>", "FAIL"),
        (entry + script % (added * 2), "FAIL"),
        (entry + added, "UNTESTED"),
        (entry, "FAIL"),
    ):
        data = observe(approved, {"/": html})
        check_observations(data)
        state = data["runs"][0]["nodes"][0]["state"]
        check = state["checks"][0]
        assert check["result"] == outcome, (data["gaps"], check)
        assert check["executed"] == (outcome != "UNTESTED")
        if outcome == "PASS":
            assert check["observed"] != check["before"] == check["after"] and state["fresh_state"]
            del check["actual"]["absent_before"]
            with pytest.raises(ValueError, match="Incomplete state"):
                check_observations(data)
    persistent = Tour.model_validate(dict(plan.model_dump(), toggles=[base]))
    assert observe(persistent, {"/": entry})["coverage"]["verified"] == 1
    assert observe(persistent, {"/": entry + script % added})["coverage"]["failed"] == 1
