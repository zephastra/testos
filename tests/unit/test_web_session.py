"""Negative controls for assistant suggestions, scope and source-free UI conclusions."""

import asyncio
import json
from io import StringIO

import pytest
from testos_cli.web_session import Decisions
from testos_contracts.web_session import SessionPlan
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
