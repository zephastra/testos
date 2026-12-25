"""The operator owns the grant, business review and separate commit ticket."""

import json
from pathlib import Path

import pytest
from testos_cli.local_retest import read, write
from testos_cli.main import app
from testos_cli.project_scan import fingerprint as sha
from testos_cli.spa_start import Grant, brief, identify, materialize, packet, sentence
from typer.testing import CliRunner


def fixture():
    settings = dict(
        target="http://127.0.0.1:3366",
        session="env:TESTOS_USER",
        database="env:TESTOS_DB",
        recovery="external",
        policy="policy.json",
    )
    grant = Grant.model_validate(
        dict(
            connection=settings,
            role="editor",
            revision="a" * 64,
            preserved="b" * 64,
            sign_in="/login",
            login_path="/login",
            page="/edit",
            auth="basic",
            assets="/static",
            reads=["/v/1"],
            endpoint="/v/1",
            method="PUT",
            status=200,
            tables=["entry"],
            journals={},
        )
    )
    goal = "Change the title to “Local only”"
    obs = dict(
        table="entry",
        sample=1,
        before=dict(title="Original"),
        columns=dict(title="caption"),
        proof=dict(title="f2"),
        tables=dict(entry=["id", "caption"]),
        journals={},
        controls=dict(fields=[dict(id="f2", tag="INPUT", label="Title")], buttons=dict(b1="Apply")),
    )
    choice = dict(
        fields=obs["proof"],
        columns=obs["columns"],
        changes=dict(title="v0"),
        table="entry",
        events={},
        assertions={},
        submit="b1",
        offer=packet(grant, goal, obs)["offer"],
    )
    return grant, goal, obs, choice


def capture(root: Path):
    grant, goal, obs, choice = fixture()
    write(root / "grant.json", grant.model_dump(mode="json"))
    write(root / "pick.json", choice)
    write(root / "offer.json", packet(grant, goal, obs))
    traffic = dict(denied=[], writes=[], gaps=[])
    write(root / "traffic.json", traffic)
    write(
        root / "capture.json",
        dict(
            goal=goal,
            account="local",
            grant=sha(read(root / "grant.json")),
            traffic=sha(traffic),
            observation=obs,
        ),
    )
    return ["spa-start", str(root), "--grant", str(root / "grant.json")]


def test_new_entry_review_has_no_write_and_no_implicit_approval(tmp_path):
    args = capture(tmp_path)
    offer = read(tmp_path / "offer.json")
    assert not any(
        v in json.dumps(offer) for v in ["Local only", "Original", "127.0.0.1", "TESTOS_"]
    )
    result = CliRunner().invoke(app, [*args, "--proposal", str(tmp_path / "pick.json")])
    assert result.exit_code == 0, result.output
    review = json.loads(result.stdout)
    assert review["status"] == "REVIEW" and review["business"] == "NOT_RUN"
    assert review["rules"][0]["changes"] == {"title": "Local only"}
    assert len(review["rules"]) == 3 and review["owner_grant_values"] > 8
    assert not (tmp_path / "accepted.json").exists()
    for digest in ["0" * 64, review["digest"]]:
        if digest == review["digest"]:
            data = read(tmp_path / "capture.json")
            data["goal"] = 'Change the title to "Changed"'
            (tmp_path / "capture.json").write_text(json.dumps(data))
        assert CliRunner().invoke(app, [*args, "--accept", digest]).exit_code != 0
        assert not (tmp_path / "accepted.json").exists()


@pytest.mark.parametrize("key", ["traffic", "offer", "grant"])
def test_changed_evidence_stops_before_draft(tmp_path, key):
    args = capture(tmp_path)
    path = tmp_path / f"{key}.json"
    data = read(path)
    data.update(
        {"traffic": {"denied": ["x"]}, "grant": {"status": 202}, "offer": {"goal": "changed"}}[key]
    )
    path.write_text(json.dumps(data))
    assert (
        CliRunner().invoke(app, [*args, "--proposal", str(tmp_path / "pick.json")]).exit_code != 0
    )
    assert not (tmp_path / "review.json").exists()


@pytest.mark.parametrize(
    "change",
    [
        dict(table="unexpected"),
        dict(fields={"title": "f1"}),
        dict(columns={"title": "private"}),
        dict(changes={"title": "v1"}),
        dict(submit="b0"),
        dict(offer="1" * 64),
        dict(approve=True),
        dict(assertions={"fake": []}),
    ],
)
def test_choice_cannot_change_boundaries(change):
    grant, goal, obs, choice = fixture()
    with pytest.raises(ValueError):
        materialize(grant, goal, obs, choice | change)


def test_require_unique_record_and_no_private_goal():
    for goal in ["no change", 'Edit https://private "a"', 'Edit "a" and "']:
        with pytest.raises(ValueError):
            sentence(goal)
    schema = dict(entry=dict(primary="id", references=[]))
    with pytest.raises(ValueError, match="Ambiguous record"):
        identify(
            [dict(value="Text", label="Title", id="f0")],
            dict(id=1, a="Text", b="Text"),
            schema,
            dict(entry=[dict(id=1, c="Text")]),
            "a" * 64,
        )


def test_agent_cannot_open_changed_offer(tmp_path, monkeypatch):
    capture(tmp_path)
    seen = []
    monkeypatch.setattr("testos_cli.spa_start.serve_goal", lambda folder, data: seen.append(data))
    args = ["spa-agent", str(tmp_path), "--offer"]
    assert CliRunner().invoke(app, [*args, "0" * 64]).exit_code != 0
    assert seen == []
    offer = read(tmp_path / "offer.json")
    assert CliRunner().invoke(app, [*args, offer["offer"]]).exit_code == 0
    assert seen == [offer]


def test_agent_draft_import_requires_no_control_entry(tmp_path):
    args = capture(tmp_path)
    (tmp_path / "start").mkdir()
    write(tmp_path / "start/proposal.json", read(tmp_path / "pick.json"))
    result = CliRunner().invoke(app, [*args, "--review"])
    assert result.exit_code == 0
    view = json.loads(result.stdout)
    assert view["business"] == "NOT_RUN" and view["writes"] == 0
    assert view["rules"] == brief(read(tmp_path / "review.json")["rules"])
    assert "Local only" in view["rules"][0]
    assert not (tmp_path / "accepted.json").exists()


def test_linked_event_review_survives_file_roundtrip(tmp_path):
    grant, goal, obs, choice = fixture()
    grant = grant.model_copy(update={"journals": {"history": "entries", "revision": "deltas"}})
    obs["journals"] = {
        "entries": ["key", "type", "ref"],
        "deltas": ["key", "type", "ref", "parent", "delta"],
    }
    choice.update(
        offer=packet(grant, goal, obs)["offer"],
        events={
            "history": dict(
                table="entries", order="key", discriminator="type", columns={"ref": "ref"}
            ),
            "revision": dict(
                table="deltas",
                order="key",
                discriminator="type",
                parent_key="parent",
                columns={"ref": "ref", "diff": "delta"},
            ),
        },
        assertions={
            "history": [["ref", "$id"]],
            "revision": [["ref", "$id"], ["diff", "$changes"]],
        },
    )
    _, _, rules = materialize(grant, goal, obs, choice)
    write(tmp_path / "review.json", dict(rules=rules))
    assert read(tmp_path / "review.json") == dict(rules=rules)
    assert "exact changes" in brief(rules)[3]
    choice["events"]["revision"]["parent_key"] = None
    with pytest.raises(ValueError):
        materialize(grant, goal, obs, choice)
