"""Pure scope, review and Agent contracts for source-free HTTPS checks."""

import json
import socket

import pytest
from testos_contracts.web_check import WebPlan, path_ok
from testos_gui.web_boundary import Boundary, carries, resolve
from testos_kernel.web_review import evaluate

ORIGIN = "https://fixture.example"
MARKER = "TestOS" + "a" * 16


def scope(**overrides):
    return WebPlan.model_validate(dict(origin=ORIGIN, views=[dict(path="/")]) | overrides)


@pytest.mark.parametrize(
    "value",
    [
        "http://fixture.example",
        "https://localhost",
        "https://127.0.0.1",
        "https://[::1]",
        "https://a@fixture.example",
        "https://fixture.example:8443",
        "https://fixture.example/",
        "https://fixture.local",
        "https://fixture.example?x",
        "https://fixture.example#",
    ],
)
def test_single_https_origin(value):
    with pytest.raises(ValueError):
        scope(origin=value)


@pytest.mark.parametrize(
    "value", ["//x", "/../x", "/q/%2e%2e", "/#/../x", "/x\\x", "/bad\n", "/a?wild=*"]
)
def test_paths(value):
    assert not path_ok(value, view=True)
    assert path_ok("/start?q=3&v=x#/home", view=True)


def test_localized_filter_keys_still_require_exact_review():
    from urllib.parse import quote

    path = "/items?" + quote("类别_from") + "=&page=1"
    other = "/items?" + quote("类别_to") + "=&page=1"
    edge = Boundary(scope(reads=[path]), "")
    assert path_ok(path) and path_ok(other)
    for ref in (path, other, path.replace("page=1", "page=2")):
        req = dict(url=ORIGIN + ref, method="GET")
        assert bool(edge.permit(req, "XHR", b"")) == (ref == path)
        assert not edge.permit(req, "Document", b"")
    for key in (
        "",
        "%61",
        "%FF",
        "%2F",
        "%26",
        "%3D",
        "%252F",
        "%0A",
        "%E8%A1",
        "类别",
        quote("类别").lower(),
        quote("a\u200bb"),
    ):
        assert not path_ok("/items?" + key + "=1")
    assert not path_ok("/items?name=%26")
    assert not path_ok("/" + quote("类别") + "?page=1")


def test_dns_mixed_answer(monkeypatch):
    def answers(*args, **kwargs):
        return [(0, 0, 0, "", (addr, 443)) for addr in ips]

    ips = ["8.8.8.8"]
    monkeypatch.setattr(socket, "getaddrinfo", answers)
    assert resolve("fixture.example") == ips[0]
    for addr in ["::1", "169.254.169.254", "192.168.1.2", "::ffff:127.0.0.1", "224.0.0.1"]:
        ips[1:] = [addr]
        with pytest.raises(ValueError):
            resolve("fixture.example")


def test_one_login_no_other_effect():
    edge = Boundary(
        scope(
            login=dict(mode="form", page="/signin", post="/auth", ready="nav"),
            reads=["/items?limit=5"],
            static_dirs=["/images/"],
        ),
        "",
    )

    def request(path, method="GET", kind="Document", extra=None):
        return edge.permit(
            dict(
                url=ORIGIN + path,
                method=method,
                headers={"Content-Type": "application/json", **(extra or {})},
            ),
            kind,
            b"{}" if method == "POST" else b"",
        )

    assert not request("/auth", "POST")
    edge.arm("login")
    assert not request("/auth", "POST", extra={"X-HTTP-Method-Override": "DELETE"})
    assert not request(".bad.test/", "POST")
    assert not request("/save", "POST")
    assert not request("/auth", "PUT")
    assert request("/auth", "POST") == "login"
    assert not request("/auth", "POST")
    with pytest.raises(ValueError):
        edge.arm("login")
    assert request("/items?limit=5", kind="XHR")
    assert not request("/items?limit=5")
    assert not request("/items?limit=6", kind="XHR")
    assert not request("/images/logo.png")
    assert request("/images/logo.png", kind="Image")
    assert not request("/images/../delete.png", kind="Image")
    assert not request("/images/start.js", kind="XHR")
    edge.expired = True
    assert not request("/")


def test_only_marker_payload():
    media = "application/x-www-form-urlencoded"
    value = "title=" + MARKER
    assert carries(value.encode(), media, "title", MARKER)
    for text in [value + "&other=1", value + "&" + value, "title=x", "other=" + MARKER]:
        assert not carries(text.encode(), media, "title", MARKER)
    media = "application/json"
    assert carries(json.dumps({"title": MARKER}).encode(), media, "title", MARKER)
    assert not carries(json.dumps({"title": MARKER, "extra": 1}).encode(), media, "title", MARKER)
    assert not carries(('{"title":0,"title":"' + MARKER + '"}').encode(), media, "title", MARKER)


def test_require_explicit_trial_and_readiness():
    trial = dict(
        disposable=True,
        recovery_confirmed=True,
        form=1,
        field="input",
        submit="button",
        create_post="/add",
        listing=1,
        rows="section",
        remove="button",
        remove_post="/remove",
        marker_key="title",
    )
    with pytest.raises(ValueError):
        scope(trial=trial)
    args = dict(views=[dict(path="/", ready="nav")])
    scope(trial=trial, **args)
    for bad in [
        dict(disposable=1),
        dict(recovery_confirmed=False),
        dict(listing=2),
        dict(remove_post="/add"),
        dict(create_post="/add?x=1"),
    ]:
        with pytest.raises(ValueError):
            scope(trial=trial | bad, **args)


def test_only_reviewed_assertions_and_choices():
    from testos_cli.web_check import proposal

    page = dict(
        page=1,
        state="LOADED",
        controls=[
            dict(id=i, kind=k, available=True, required=False, eligible=True)
            for i, k in enumerate(["password", "text"], 1)
        ],
        exercises=[],
        shape="a" * 64,
        metrics=dict(overflow_px=0, covered_centers=0, broken_images=0),
    )
    observed = dict(
        pages=[page], interactions=[], checks=[], login="NONE", stop=None, gaps={}, incidents={}
    )
    plan = scope()
    record = dict(observed=observed, summary=evaluate(plan, observed))
    assert record["summary"]["gate"] == "INCONCLUSIVE"
    offered = dict(page=1, control=2)
    for invalid in [
        dict(page=True, control=2),
        dict(page=1, control=1),
        offered | dict(action="submit"),
    ]:
        with pytest.raises(ValueError):
            proposal(plan, record, dict(probes=[invalid]))
    result = proposal(plan, record, dict(probes=[offered]))
    assert result.views[0].shape == page["shape"] and result.views[0].exercises == [2]
    assert not plan.views[0].exercises
    assert evaluate(result, observed)["gate"] == "INCONCLUSIVE"
    page["exercises"] = [dict(id=2, matched=True)]
    assert evaluate(result, observed)["gate"] == "PASS"
    assert evaluate(result, observed | dict(gaps={"request_failed": 1}))["gate"] == "INCONCLUSIVE"
    page["metrics"]["overflow_px"] = 8
    assert evaluate(result, observed)["findings"][0]["rule"] == "UI-008"
