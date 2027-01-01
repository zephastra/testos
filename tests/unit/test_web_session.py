"""Negative controls for assistant suggestions, scope and source-free UI conclusions."""

import asyncio
import json
from io import StringIO

import pytest
from testos_cli.web_session import Decisions
from testos_contracts.web_session import GuidedPlan, SessionPlan, parse_plan
from testos_gui.web_boundary import Boundary
from testos_gui.web_observe import sample
from testos_kernel.web_session import evaluate


def config():
    return dict(
        site=dict(origin="https://fixture.example", views=[dict(path="/")]),
        compare=dict(
            page=1,
            table="table",
            key="Ref",
            field="Stage",
            opener="button",
            detail="aside",
            detail_key="b",
            detail_field="span",
        ),
    )


def test_display_intent_compiles_a_closed_plan():
    intent = dict(page=2, via="Items", key="Ref", field="Priority", caption="Inspect")
    site = dict(origin="https://fixture.example", views=[dict(path="/"), dict(path="/list")])
    plan = parse_plan(dict(site=site, intent=intent))
    assert isinstance(plan, GuidedPlan) and plan.guide.links == {"1": "Items"}
    assert plan.steps[0].destination == 2 and plan.compare.after == [1]
    assert parse_plan(plan.model_dump()) == plan
    for overrides in (
        dict(steps=[]),
        dict(compare=None),
        dict(guide=dict(links={})),
        dict(intent=intent | dict(page=3)),
        dict(intent=intent | dict(key="Priority")),
        dict(intent=intent | dict(opener="a")),
        dict(intent=intent | dict(via=None)),
    ):
        with pytest.raises(ValueError):
            parse_plan(dict(site=site, intent=intent) | overrides)


def test_guided_scopes_keep_existing_fingerprints_and_bind_observed_links():
    original = config()
    assert parse_plan(original).model_dump() == SessionPlan.model_validate(original).model_dump()
    assert "guide" not in parse_plan(original).model_dump()
    original["compare"]["caption"] = "View"
    original["site"]["views"].append(dict(path="/other"))
    original["steps"] = [dict(page=1, kind="navigate", title="List", destination=2)]
    for guide in (
        {},
        dict(links={"2": "List"}),
        dict(links={"1": "List"}, reads=[dict(page=2, paths=["/other"])]),
    ):
        with pytest.raises(ValueError):
            parse_plan(original | dict(guide=guide))
    assert isinstance(parse_plan(original | dict(guide=dict(links={"1": "List"}))), GuidedPlan)


def test_page_scoped_query_requires_origin_frame_page_limits_and_exact_filter_values():
    from types import SimpleNamespace

    from testos_gui.web_session import Session

    cfg = config()
    cfg["compare"]["caption"] = "Read"
    cfg["site"]["views"].append(dict(path="/next"))
    cfg["guide"] = dict(
        reads=[
            dict(
                page=2,
                paths=["/filter"],
                query="defaults",
                integers=dict(size=20),
                values=dict(page=["1"]),
            ),
            dict(page=1, paths=["/section", "/chart"], query="generated", limit=1),
        ]
    )
    plan = GuidedPlan.model_validate(cfg)
    net = Boundary(plan.site, "")
    session = Session(plan, net, lambda _: None, None)
    origin = plan.site.origin
    session.page = SimpleNamespace(url=origin + "/")

    def get(path, kind="Fetch"):
        return net.permit(dict(url=origin + path, method="GET"), kind, b"")

    valid = "/filter?%E7%B1%BB%E5%9E%8B=&page=1&size=20"
    assert not get(valid)
    assert not get("/section?x=1&x=2")
    assert get("/section?range=week", "XHR") == "page_read"
    assert not get("/chart")
    session.page.url = origin + "/next"
    for path in (
        "/filter",
        "/filter?id=1",
        "/filter?page=2",
        "/filter?size=21",
        "/filter?size=0",
        "/filter?page=1&page=1",
        "/filter/x?page=1",
        "/filter?%61=",
    ):
        assert not get(path)
    assert not get(valid, "Document") and not get(valid, "Script")
    assert not net.permit(dict(url="https://other.example" + valid, method="GET"), "Fetch", b"")
    assert not net.permit(dict(url=origin + valid, method="POST"), "Fetch", b"x")
    assert get(valid) == "page_read"
    assert not get(valid)
    assert session.report["page_reads"] == [1, 1]


@pytest.mark.parametrize(
    "path",
    [
        "/details",
        "//elsewhere/{id}",
        "/prefix{id}",
        "/{id}/{id}",
        "/details?{id}=value",
        "/details?q=a{id}",
        "/../{id}",
        "/*/{id}",
    ],
)
def test_no_broad_detail_paths(path):
    data = config()
    data["compare"]["detail_read"] = path
    with pytest.raises(ValueError):
        SessionPlan.model_validate(data)


def test_exact_bound_read_once():
    plan = SessionPlan.model_validate(config())
    net = Boundary(plan.site, "")
    net.detail_fetch = "/item?ref=abc"
    req = dict(url=plan.site.origin + net.detail_fetch, method="GET")
    for kind in ("Document", "Image", "Script"):
        assert not net.permit(req, kind, b"")
    assert not net.permit(req | dict(url=req["url"] + "1"), "XHR", b"")
    assert not net.permit(req | dict(method="POST"), "Fetch", b"payload")
    assert net.permit(req, "Fetch", b"") == "detail"
    assert not net.permit(req, "XHR", b"")


def test_read_only_session_rejects_legacy_effects_and_unscoped_actions():
    data = config()
    data["site"]["interactions"] = [dict(page=1, action="click", target="button", appears="main")]
    with pytest.raises(ValueError):
        SessionPlan.model_validate(data)
    for invalid in (
        dict(kind="click", target="a"),
        dict(kind="fill", text="Secret"),
        dict(kind="navigate", destination=2),
        dict(kind="wait", target="a", after=[1]),
    ):
        with pytest.raises(ValueError):
            SessionPlan.model_validate(
                config() | dict(steps=[dict(page=1, title="step", **invalid)])
            )


def test_probes_obey_supported_constraints():
    field = dict(type="text", low=12, high=-1, safe=True, empty=True)
    assert len(sample(field, "fill", "")) == 12
    assert sample(field | dict(low=0, pattern=r"\d{3}"), "fill", "") == "444"
    assert sample(field | dict(type="number", min="4", max="12", step="2"), "fill", "") == "4"


def test_missing_proof_cannot_pass():
    plan = SessionPlan.model_validate(config())
    good = dict(
        states=[dict(page=1, truncated=False)],
        actions=[dict(page=1, to=1, id=0, completed=True)],
        login="NONE",
        recovery="NOT_REQUIRED",
        posts={},
        stop=None,
        gaps={},
        incidents={},
        comparison=dict(unique=True, opened=True, same_record=True, matched=True),
    )
    assert evaluate(plan, good)["gate"] == "PASS"
    goal = parse_plan(
        dict(
            site=config()["site"],
            intent=dict(page=1, key="Ticket", field="Priority", caption="View"),
        )
    )
    proof = dict(
        list_source="column", detail_source="label_pairs", dialog_count=1, unique_entry=True
    )
    assert evaluate(goal, good | dict(comparison=good["comparison"] | proof))["gate"] == "PASS"
    for missing in proof:
        evidence = good["comparison"] | {k: v for k, v in proof.items() if k != missing}
        assert evaluate(goal, good | dict(comparison=evidence))["gate"] == "INCONCLUSIVE"
    for bad in (
        dict(stop="aborted"),
        dict(gaps=dict(transport=1)),
        dict(posts=dict(create=200)),
        dict(actions=[]),
        dict(states=[]),
        dict(recovery="REQUIRED"),
        dict(comparison=good["comparison"] | dict(same_record=False, matched=False)),
        dict(comparison=good["comparison"] | dict(matched=1)),
    ):
        assert evaluate(plan, good | bad)["gate"] == "INCONCLUSIVE"


def test_agent_json_lines(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", StringIO('{"choose":"pause"}\n{"choose":"resume"}\n'))
    decisions = Decisions("agent", None, "", None)
    for i, answer in enumerate(("pause", "resume"), 1):
        assert asyncio.run(decisions(dict(turn=i))) == dict(choose=answer)
        assert json.loads(capsys.readouterr().out)["turn"]["turn"] == i
