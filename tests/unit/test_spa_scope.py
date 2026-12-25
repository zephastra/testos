import json

import pytest
from testos_cli.local_retest import read, write
from testos_cli.main import app
from testos_cli.spa_scope import Owner, derive
from typer.testing import CliRunner

ORIGIN = "http://127.0.0.1:3456"
TARGET = ORIGIN + "/view"


def entry(path, method="GET", kind="xhr"):
    return {"request": {"method": method, "url": ORIGIN + path}, "_resourceType": kind}


@pytest.fixture
def capture():
    return {
        "log": {
            "entries": [
                entry("/signin", kind="document"),
                entry("/signin", "POST"),
                entry("/view", kind="document"),
                entry("/static/t.css", kind="stylesheet"),
                entry("/records/1"),
                entry("/fields"),
                entry("/fields"),
                entry("/metrics", "POST"),
            ]
        }
    }


@pytest.fixture
def owner():
    return Owner(
        role="editor",
        assets="/static",
        auth="basic",
        endpoint="/records/1",
        method="PUT",
        status=200,
        tables=["items"],
        revision="a" * 64,
        preserved="b" * 64,
        journals={"events": "logs", "history": "changes"},
    )


def test_scope_approval_is_offline_and_binds_routes_and_event_order(tmp_path, owner, capture):
    config = tmp_path / "owner.json"
    recording = tmp_path / "routes.har"
    output = tmp_path / "grant.json"
    write(config, owner.model_dump(mode="json"))
    write(recording, capture)
    args = ["spa-scope", str(config), str(recording), TARGET, str(output)]
    runner = CliRunner()
    proposal = runner.invoke(app, args)
    assert proposal.exit_code == 0, proposal.output
    preview = json.loads(proposal.stdout)
    assert preview["requests"] == 0 and preview["status"] == "REVIEW" and not output.exists()
    grant = preview["grant"]
    assert grant["reads"] == ["/fields", "/records/1"] and grant["suppress"] == ["/metrics"]
    assert grant["method"] == "PUT" and grant["endpoint"] == "/records/1"
    assert grant["connection"]["recovery"] == "external"
    approved = [*args, "--approve", preview["digest"]]
    original = recording.read_bytes()
    capture["log"]["entries"].append(entry("/extra"))
    recording.write_text(json.dumps(capture))
    assert runner.invoke(app, approved).exit_code == 2 and not output.exists()
    recording.write_bytes(original)
    raw = config.read_bytes()
    reordered = read(config)
    reordered["journals"] = dict(reversed(list(reordered["journals"].items())))
    config.write_text(json.dumps(reordered))
    assert runner.invoke(app, approved).exit_code == 2 and not output.exists()
    config.write_bytes(raw)
    assert runner.invoke(app, approved).exit_code == 0 and read(output) == grant
    assert runner.invoke(app, approved).exit_code == 2


@pytest.mark.parametrize(
    "effect",
    [
        entry("/records/1", "PUT"),
        entry("/other", "DELETE"),
        entry("/another", kind="document"),
        entry("/metrics"),
        entry("/route?value=1"),
        entry("/%2F"),
        entry("/../hidden"),
        {"request": {"url": "http://127.0.0.1:34567/data", "method": "GET"}},
        {"request": {"url": ORIGIN + "/fields", "method": "GET", "headers": []}},
    ],
)
def test_no_grant_from_out_of_scope_recordings(owner, capture, effect):
    capture["log"]["entries"].append(effect)
    with pytest.raises(ValueError):
        derive(owner, TARGET, capture)


def test_one_observed_signin_and_read_before_edit_required(owner, capture):
    rows = capture["log"]["entries"]
    rows.insert(2, entry("/signin", "POST"))
    with pytest.raises(ValueError):
        derive(owner, TARGET, capture)
    rows.pop(2)
    rows.pop(4)
    with pytest.raises(ValueError):
        derive(owner, TARGET, capture)


def test_browser_projection_drops_content_and_suggests_only_static_tree(owner, capture, tmp_path):
    rows = capture["log"]["entries"]
    rows.extend([entry("/static/f/f.woff", kind="font"), entry("/static/alert.svg", kind="fetch")])
    rows[4]["request"]["url"] += "?q=private-marker"
    for row in rows:
        row.update(response={"content": {"text": "private-marker"}})
        row["request"].update(headers=[dict(name="X-Test", value="private-marker")])
    config = tmp_path / "owner.json"
    path = tmp_path / "raw.har"
    out = tmp_path / "grant.json"
    write(config, owner.model_dump(mode="json", exclude={"assets"}))
    write(path, capture)
    args = ["spa-scope", str(config), str(path), TARGET, str(out)]
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 2
    args.append("--browser-har")
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert "private-marker" not in result.output and not out.exists()
    proposal = json.loads(result.stdout)
    assert proposal["review_static_prefix"] == "/static/"
    assert proposal["review_path_scope"] == {"queries_removed": 1, "query_values_bound": False}
    assert proposal["grant"]["reads"] == ["/fields", "/records/1"]
    approve = [*args, "--approve", proposal["digest"]]
    original = path.read_bytes()
    for extra in [
        entry("/static/dynamic"),
        entry("/static/drop", "POST"),
        entry("/action?details", "POST"),
        entry("/token/private-marker"),
        entry("/another", kind="document"),
    ]:
        path.write_text(json.dumps({"log": {"entries": [*rows, extra]}}))
        result = runner.invoke(app, approve)
        assert result.exit_code == 2 and not out.exists() and "private-marker" not in result.output
    path.write_bytes(original)
    assert runner.invoke(app, approve).exit_code == 0
    assert read(out) == proposal["grant"] and "private-marker" not in out.read_text()


def test_unrelated_tree_does_not_suggest_root(owner, capture):
    capture["log"]["entries"].append(entry("/elsewhere/font.woff", kind="font"))
    with pytest.raises(ValueError):
        derive(owner.model_copy(update={"assets": None}), TARGET, capture)
