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
                entry("/static/t.css"),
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
