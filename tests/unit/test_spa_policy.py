"""Offline policy drafts must not authorize a browser action, collect secrets or self-approve."""

import json

import pytest
from testos_cli.local_retest import read, write
from testos_cli.main import app
from testos_cli.spa_connection import load_connection
from testos_cli.spa_policy import compare, generate, load_settings, observe
from typer.testing import CliRunner

ORIGIN = "http://127.0.0.1:3344"


def request(method, path, kind="xhr"):
    return dict(
        _resourceType=kind,
        request=dict(
            method=method,
            url=ORIGIN + path,
            headers=[dict(name="Cookie", value="hidden-header")],
            postData=dict(text="hidden-input"),
        ),
        response=dict(status=200, content=dict(text="hidden-response")),
    )


@pytest.fixture
def trial(tmp_path):
    config = tmp_path / "connection.json"
    write(config, dict(target=ORIGIN, policy="policy.json", session="env:TESTOS_ACCOUNT"))
    har = tmp_path / "page.har"
    items = [
        request("GET", "/private"),
        request("GET", "/editor", "document"),
        request("GET", "/static/app.js", "script"),
        request("GET", "/items/2?name=hidden-query"),
        request("GET", "/items/2"),
        request("GET", "/items"),
        request("POST", "/refresh"),
        request("GET", "/tokens/hidden-value"),
        request("GET", "/api/%2e%2e/private"),
        request("GET", "/" + "a" * 32),
        request("PATCH", "/items/2"),
        dict(request=dict(method="GET", url=ORIGIN + "0/hidden-remote")),
        request("GET", "/another", "document"),
        request("GET", "/hidden-other"),
    ]
    write(har, dict(log=dict(entries=items)))
    return config, har, tmp_path / "draft"


def invoke(trial, *args, ok=True):
    settings, _, folder = trial
    result = CliRunner().invoke(app, ["spa-policy", str(settings), str(folder), *args])
    assert "hidden-" not in result.output
    assert (result.exit_code == 0) == ok, result.output
    return json.loads(result.stdout) if ok else result.output


def start(trial, *args, ok=True):
    return invoke(
        trial,
        "--har",
        str(trial[1]),
        "--page",
        "/editor",
        "--assets",
        "/static",
        "--table",
        "items",
        *args,
        ok=ok,
    )


def fill(trial):
    f = trial[2] / "review.json"
    sheet = read(f)
    p = sheet["policy"]
    p.update(columns={"items": ["id", "color"]}, action="Apply", auth="basic", revision="b" * 64)
    p["scope"].update(
        role="editor",
        sign_in="/login",
        login_path="/login",
        labels=["Color", "Apply"],
        status=200,
        before={"color": "Blue"},
        changes={"color": "Green"},
    )
    if p["streams"] is None:
        p.update(streams={}, expected={})
    f.write_text(json.dumps(sheet), encoding="utf8")
    return sheet


def test_only_metadata_for_one_local_view_survives(trial):
    config, _, folder = trial
    result = start(trial)
    assert result["status"] == "DRAFT" and result["writes"] == 0
    assert result["query_paths"] == ["/items/2"] and result["post_hints"] == ["/refresh"]
    sheet = read(folder / "review.json")
    for file in folder.iterdir():
        assert "hidden-" not in file.read_text(encoding="utf8")
    scope = sheet["policy"]["scope"]
    assert scope["reads"] == ["/items", "/items/2"]
    assert scope["endpoint"] == "/items/2" and scope["method"] == "PATCH"
    assert scope["status"] is None and scope["changes"] is None
    assert "refresh" not in scope
    assert "scope.role" in invoke(trial, "--review", ok=False)
    assert not config.with_name("policy.json").exists()


@pytest.mark.parametrize(
    "method,path", [("PUT", "/items"), ("DELETE", "/items/2"), ("PATCH", "/items/2?id=1")]
)
def test_ambiguous_edit_and_wrong_target_do_not_infer_a_write(trial, method, path):
    config, har, _ = trial
    rows = read(har)
    rows["log"]["entries"].insert(5, request(method, path))
    har.write_text(json.dumps(rows), encoding="utf8")
    scope, _ = observe(har, ORIGIN, "/editor", "/static")
    assert "method" not in scope and "endpoint" not in scope
    with pytest.raises(ValueError):
        observe(har, "http://127.0.0.1:8888", "/editor", "/static")
    with pytest.raises(ValueError):
        generate(load_settings(config), har, "/editor", "/static", ["items"], True, None)


def test_new_confirmation_required_for_any_edit_and_no_overwrite(trial):
    config, _, folder = trial
    start(trial)
    sheet = fill(trial)
    result = invoke(trial, "--review")
    assert result["counts"]["observed"] == 4
    assert result["counts"]["declared"] == 3
    assert result["counts"]["checks_reused"] == 0
    assert not config.with_name("policy.json").exists()
    sheet["policy"]["scope"]["reads"] = ["/items/2", "/other"]
    (folder / "review.json").write_text(json.dumps(sheet), encoding="utf8")
    invoke(trial, "--accept", result["digest"], ok=False)
    assert not config.with_name("policy.json").exists()
    corrected = invoke(trial, "--review")
    assert corrected["counts"]["removed"] == 1
    assert corrected["counts"]["observed"] == 3
    result = invoke(trial, "--accept", corrected["digest"])
    assert result["writes"] == 0 and result["business"] == "NOT_RUN"
    assert load_connection(config)[1].scope.reads == ["/items/2", "/other"]
    invoke(trial, "--accept", corrected["digest"], ok=False)
    assert not (folder / "run").exists()


def test_preexisting_policy_is_never_overwritten(trial):
    config, _, folder = trial
    start(trial)
    fill(trial)
    digest = invoke(trial, "--review")["digest"]
    original = config.with_name("policy.json")
    write(original, {"owner": "keep"})
    invoke(trial, "--accept", digest, ok=False)
    assert read(original) == {"owner": "keep"}
    assert not (folder / "receipt.json").exists()


def test_cannot_remove_checks_or_edit_preapproved_target(trial):
    checks = trial[0].with_name("checks.json")
    write(
        checks,
        dict(
            streams={
                "audit": dict(table="history", order="id", where=["kind", "item"], columns=["name"])
            },
            expected={"audit": [["Green"]]},
        ),
    )
    start(trial, "--checks", str(checks))
    sheet = fill(trial)
    summary = invoke(trial, "--review")
    assert summary["counts"]["checks_reused"] == 6
    assert summary["journal_checks"] == 1
    for key, value in [("streams", {}), ("expected", {"audit": [["Purple"]]})]:
        modified = sheet | {"policy": sheet["policy"] | {key: value}}
        (trial[2] / "review.json").write_text(json.dumps(modified), encoding="utf8")
        invoke(trial, "--review", ok=False)
    sheet["policy"]["scope"]["page"] = "/elsewhere"
    (trial[2] / "review.json").write_text(json.dumps(sheet), encoding="utf8")
    invoke(trial, "--review", ok=False)


def test_grant_metadata_cannot_expand_during_review(trial, monkeypatch):
    settings, _, folder = trial
    settings.write_text(json.dumps(read(settings) | {"database": "env:TESTOS_DB"}), encoding="utf8")
    monkeypatch.setattr(
        "testos_cli.spa_policy.granted_columns", lambda database, tables: {"items": ["id", "color"]}
    )
    start(trial, "--grants")
    sheet = fill(trial)
    draft = invoke(trial, "--review")
    assert draft["counts"]["observed"] == 6
    sheet["policy"]["columns"]["items"].append("other")
    (folder / "review.json").write_text(json.dumps(sheet), encoding="utf8")
    invoke(trial, "--review", ok=False)
    fill(trial)
    settings.write_text(
        json.dumps(read(settings) | {"target": "http://127.0.0.1:4321"}), encoding="utf8"
    )
    invoke(trial, "--accept", draft["digest"], ok=False)


def test_sets_reordered_are_not_counted_as_corrections():
    policy = dict(scope=dict(tables=["b", "a"], reads=["/one", "/two"], method="PATCH"))
    current = dict(scope=dict(tables=["a", "b"], reads=["/two", "/one"], method="PUT"))
    result = compare(
        dict(candidate=policy, supplied=dict(scope=dict(tables=["b", "a"])), checks={}), current
    )
    assert result == dict(
        total=5, observed=2, declared=2, checks_reused=0, added=0, corrected=1, removed=0
    )


@pytest.fixture
def assisted(trial, monkeypatch):
    settings, _, folder = trial
    settings.write_text(json.dumps(read(settings) | {"database": "env:TESTOS_DB"}), encoding="utf8")
    grants = {
        "items": ["id", "color"],
        "audit": ["seq", "subject", "op", "pk"],
        "logs": ["serial", "bucket", "parent", "row", "doc", "diff"],
    }
    monkeypatch.setattr(
        "testos_cli.spa_policy.granted_columns",
        lambda database, tables: {k: grants[k] for k in tables},
    )
    controls = settings.with_name("controls.json")
    goal = settings.with_name("goal.json")
    write(
        controls,
        dict(
            fields=[dict(id="f1", tag="INPUT", label="Color")],
            buttons={"b2": "Apply", "b3": "Back"},
        ),
    )
    write(
        goal,
        dict(
            before={"color": "Blue"},
            changes={"color": "Green"},
            events={
                "history": [["operation", "Updated"], ["entity", "35"]],
                "version": [["entity", "35"], ["snapshot", "$after"], ["difference", "$changes"]],
            },
        ),
    )
    result = start(
        trial,
        "--grants",
        "--goal",
        str(goal),
        "--controls",
        str(controls),
        "--journal-table",
        "audit",
        "--journal-table",
        "logs",
    )
    assert result["status"] == "CHOOSE" and result["writes"] == 0
    schema = read(folder / result["schema"])
    assert schema["additionalProperties"] is False and "expected" not in schema["properties"]
    packet = read(folder / "offer.json")
    for hidden in ("Blue", "Green", "Updated", ORIGIN, "/items", "TESTOS_DB", "hidden-"):
        assert hidden not in json.dumps(packet)
    assert not (folder / "source.json").exists()
    choice = dict(
        offer=packet["offer"],
        fields={"color": "f1"},
        submit="b2",
        table="items",
        columns={"color": "color"},
        events={
            "history": dict(
                table="audit",
                order="seq",
                discriminator="subject",
                columns={"operation": "op", "entity": "pk"},
            ),
            "version": dict(
                table="logs",
                order="serial",
                discriminator="bucket",
                parent_key="parent",
                columns={"entity": "row", "snapshot": "doc", "difference": "diff"},
            ),
        },
    )
    return settings.with_name("agent.json"), choice


def test_assisted_policy_preserves_log_scope_and_local_values(trial, assisted):
    settings, _, folder = trial
    proposal, choice = assisted
    write(proposal, choice)
    assert invoke(trial, "--proposal", str(proposal))["status"] == "DRAFT"
    assert read(folder / "selection.json") == {
        k: choice[k] for k in ("fields", "table", "submit", "columns")
    }
    sheet = read(folder / "review.json")
    policy = sheet["policy"]
    assert policy["expected"] == dict(
        history=[["Updated", "35"]], version=[["35", {"color": "Green"}, {"color": "Green"}]]
    )
    assert policy["streams"]["version"]["links"] == [
        ["parent", "history", "seq"],
        ["row", "history", "pk"],
    ]
    assert policy["streams"]["version"]["objects"] == {"doc": ["color"], "diff": []}
    assert policy["streams"]["version"]["where"] == ["bucket", "items"]
    assert "scope.role" in invoke(trial, "--review", ok=False)
    policy["scope"].update(role="editor", sign_in="/login", login_path="/login", status=200)
    policy.update(auth="basic", revision="b" * 64)
    review = folder / "review.json"
    review.write_text(json.dumps(sheet), encoding="utf8")
    info = invoke(trial, "--review")
    c = info["counts"]
    assert info["inputs"] == {
        "scope_values": 3,
        "goal_values": 12,
        "journal_tables": 2,
        "control_values": 5,
    }
    assert c["selected"] == 13 and c["checks_reused"] == 0 and c["expanded"] > 0
    assert c["total"] == sum(v for k, v in c.items() if k not in {"total", "removed"})
    assert not settings.with_name("policy.json").exists()
    for change in (
        dict(action="Back"),
        dict(expected={}, streams={}),
        dict(scope=policy["scope"] | {"changes": {"color": "Red"}}),
    ):
        review.write_text(json.dumps(sheet | {"policy": policy | change}), encoding="utf8")
        invoke(trial, "--review", ok=False)
    review.write_text(json.dumps(sheet), encoding="utf8")
    assert invoke(trial, "--accept", info["digest"])["writes"] == 0
    assert load_connection(settings)[1].expected == policy["expected"]


@pytest.mark.parametrize("name", ["offer.json", "selection.json", "choice.json", "request.json"])
def test_review_rechecks_every_source_before_export(trial, assisted, name):
    proposal, choice = assisted
    write(proposal, choice)
    invoke(trial, "--proposal", str(proposal))
    folder = trial[2]
    review = folder / "review.json"
    sheet = read(review)
    policy = sheet["policy"]
    policy["scope"].update(role="editor", sign_in="/login", login_path="/login", status=200)
    policy.update(auth="basic", revision="b" * 64)
    review.write_text(json.dumps(sheet), encoding="utf8")
    pin = invoke(trial, "--review")["digest"]
    path = folder / name
    path.write_text(json.dumps(read(path) | {"submit": "b3"}), encoding="utf8")
    invoke(trial, "--accept", pin, ok=False)
    assert not trial[0].with_name("policy.json").exists()


@pytest.mark.parametrize(
    "problem", ["unknown", "extra", "digest", "drop", "scope", "link", "repeat", "changed"]
)
def test_agent_cannot_invent_permissions_or_rewrite_assertions(trial, assisted, problem):
    folder = trial[2]
    proposal, choice = assisted
    second = choice["events"]["version"]
    if problem == "unknown":
        choice["fields"]["color"] = "f9"
    elif problem == "extra":
        choice["expected"] = {}
    elif problem == "digest":
        choice["offer"] = "0" * 64
    elif problem == "drop":
        del choice["events"]["version"]
    elif problem == "scope":
        second["columns"]["snapshot"] = "other"
    elif problem == "link":
        del second["parent_key"]
    elif problem == "repeat":
        second["columns"]["difference"] = "doc"
    else:
        original = read(folder / "offer.json")
        (folder / "offer.json").write_text(
            json.dumps(original | {"change": ["price"]}), encoding="utf8"
        )
    write(proposal, choice)
    invoke(trial, "--proposal", str(proposal), ok=False)
    assert not (folder / "review.json").exists()
    assert not trial[0].with_name("policy.json").exists()
