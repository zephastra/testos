"""Single-edit rehearsal, data attribution and projection boundaries."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from testos_cli.spa import events
from testos_cli.spa_flow import Rehearsal, generate, related_reads, verify_selection
from testos_cli.spa_journal import Stream, journal
from testos_cli.spa_storage import snapshot
from testos_contracts.spa import Selection, SpaEdit, SpaSetup


@pytest.fixture()
def example():
    grant = SpaSetup.model_validate(
        dict(
            role="editor",
            login=dict(path="/session", identity="user", password_key="pw"),
            page="/edit",
            endpoint="/things/2",
            assets="/assets",
            status=200,
            labels=["Ink", "Accept", "Dismiss"],
            submit="Accept",
            reads=["/things/2", "/things"],
            tables=["things"],
            sample=2,
            changes={"ink": "Black"},
        )
    )
    plan = SpaEdit(
        **grant.model_dump(exclude={"sample", "login", "tables", "unchanged"}),
        before={"ink": "Blue"},
        projections={"preserved": ("a" * 64, "a" * 64)},
    )
    obs = dict(
        proof={"ink": "f1"},
        offer=dict(fields=[{"id": "f1", "label": "Ink"}], buttons={"b0": "Accept"}, change=["ink"]),
    )
    proposal = dict(fields={"ink": "f1"}, columns={"ink": "ink"}, table="things", submit="b0")
    facts = dict(
        wire=dict(
            method="PATCH",
            endpoint="/things/2",
            reads=["/things/2"],
            assets=["/assets"],
            suppress=[],
            refresh=[],
        ),
        storage=dict(tables=["things"], sample=2),
        login={},
        screen="/start",
    )
    return grant, plan, obs, proposal, facts


def test_rehearsal_never_dispatches(example):
    _, plan, _, _, _ = example
    ev = events()
    boundary = Rehearsal("http://127.0.0.1:4321", plan, ev)
    stopped = []
    route = SimpleNamespace(
        request=SimpleNamespace(
            method="PATCH",
            url=boundary.origin + plan.endpoint,
            redirected_from=None,
            headers={"content-type": "application/json"},
            post_data_buffer=b'{"ink":"Black"}',
        ),
        abort=lambda: stopped.append(True),
    )
    with pytest.raises(ValueError):
        boundary.arm()
    boundary.intercept()
    boundary.handle(route)
    assert boundary.proposed == {"method": "PATCH", "endpoint": plan.endpoint}
    from testos_cli.project_scan import fingerprint

    assert boundary.body_digest == fingerprint({"ink": "Black"})
    assert ev["writes"] == []
    boundary.handle(route)
    assert stopped == [True, True] and ev["denied"] and ev["writes"] == []


def test_no_silent_authority_or_model_credit(example):
    grant, _, obs, proposal, facts = example
    setup, score = generate(grant, obs, proposal, facts, False)
    assert setup.model_dump()["reads"] == ["/things/2", "/things"]
    assert score["model"] == 0 and score["scripted"] == 4
    assert "/reads/1" in score["external_paths"]
    assert "/labels/2" in score["external_paths"]
    assert "/login/path" in score["external_paths"]
    _, live = generate(grant, obs, proposal, facts, True)
    assert live["model"] == 4 and live["denominator"] == score["denominator"]
    assert live["observed"] + live["external"] + 4 == live["denominator"]
    facts["wire"]["reads"].append("/outside")
    with pytest.raises(ValueError):
        generate(grant, obs, proposal, facts, True)


def test_only_incidental_hint_absence_is_tolerated(example):
    _, plan, obs, proposal, _ = example
    choice = Selection(fields=proposal["fields"], submit=proposal["submit"])
    changed = deepcopy(obs)
    changed["offer"]["buttons"]["b1"] = "Dismiss"
    verify_selection(plan, obs, changed, choice)
    for issue in ("duplicate", "field", "action", "sample"):
        changed = deepcopy(obs)
        if issue == "duplicate":
            changed["offer"]["buttons"]["b1"] = "Accept"
        if issue == "field":
            changed["offer"]["fields"][0]["label"] = "Other"
        if issue == "action":
            changed["offer"]["buttons"]["b0"] = "Dismiss"
        if issue == "sample":
            changed["proof"]["ink"] = "f3"
        with pytest.raises(ValueError):
            verify_selection(plan, obs, changed, choice)


def test_related_reads_require_scope_and_verified_sample(example):
    grant, *_ = example
    calls = []
    values = [dict(id=2, ink="Blue")]
    site = SimpleNamespace(
        learned=dict(table="things", path=["record"]),
        setup=grant,
        read_json=lambda route: calls.append(route) or {"record": values},
    )
    schema = dict(things=dict(primary="id", references=[]))
    rows = dict(things=deepcopy(values))
    assert related_reads(site, schema, rows) == ["/things"]
    assert calls == ["/things"]
    values[0]["ink"] = "unrelated"
    with pytest.raises(ValueError):
        related_reads(site, schema, rows)


def test_projection_hides_unapproved_values_and_requires_complete_rows(example):
    grant, *_ = example
    rows = dict(things=[dict(id=2, ink="Blue", stamp={"pg": "2021-01-01"})])

    def sql(statement):
        meta = dict(
            things=dict(
                keys=[["p", 1, "id", None, None, None]],
                columns=dict(id="integer", ink="text", stamp="timestamp", private_token="text"),
            )
        )
        if "LIMIT 33" not in statement:
            return json.dumps(meta)
        assert "private_token" not in statement and '"stamp"::text' in statement
        assert "READ ONLY" in statement and "TimeZone='UTC'" in statement
        return json.dumps(dict(catalog=meta, records=rows, journal={}))

    for bad in [
        None,
        {},
        dict(things=["id", "id"]),
        dict(things=["ink"]),
        dict(things=["id", "private_token"]),
    ]:
        with pytest.raises(ValueError):
            snapshot(sql, grant, bad)
    allowed = dict(things=["id", "ink", "stamp"])
    assert snapshot(sql, grant, allowed)[1] == rows
    del rows["things"][0]["stamp"]
    with pytest.raises(ValueError):
        snapshot(sql, grant, allowed)


def test_journal_requires_one_parent_matching_all_links():
    streams = {
        k: Stream.model_validate_json(json.dumps(v))
        for k, v in dict(
            log=dict(table="logs", order="id", where=["kind", "event"], columns=["item"]),
            delta=dict(
                table="diffs",
                order="id",
                where=["group", "event"],
                columns=["body"],
                links=[["parent", "log", "id"], ["item", "log", "item"]],
                objects={"body": ["ink"]},
            ),
        ).items()
    }
    rows = dict(
        log=[dict(id="1", item="7"), dict(id="2", item="8")],
        delta=[dict(id="9", parent="1", item="7", body='{"ink":"Blue","other":1}')],
    )

    def sql(statement):
        assert "READ ONLY" in statement and "LIMIT 33" in statement
        return json.dumps(rows)

    assert journal(sql, streams)["delta"] == [[dict(ink="Blue")]]
    rows["delta"][0]["item"] = "8"
    with pytest.raises(ValueError):
        journal(sql, streams)


def test_partial_configuration_without_original_profile(example, tmp_path):
    import typer
    from testos_cli.spa_flow import gaps, infer, rebuild, spa_config

    grant, _, obs, proposal, facts = example
    bundle = dict(format="edit-observations/1", observation=obs, selection=proposal, facts=facts)
    missing = gaps(infer(obs, proposal, facts), grant)
    assert "method" not in missing and "submit" not in missing and "sample" not in missing
    assert rebuild(bundle, missing) == generate(grant, obs, proposal, facts, True)[0]
    ob, ext, out = (tmp_path / k for k in ("obs.json", "inputs.json", "profile.json"))
    ob.write_text(json.dumps(bundle))
    ext.write_text(json.dumps(missing))
    spa_config(ob, ext, out)
    assert SpaSetup.model_validate_json(out.read_bytes()) == rebuild(bundle, missing)
    with pytest.raises(typer.BadParameter):
        spa_config(ob, ext, out)
    with pytest.raises(ValueError):
        rebuild(bundle, missing | dict(method="PUT"))
    bundle["selection"]["fields"]["ink"] = "f3"
    with pytest.raises(ValueError):
        rebuild(bundle, missing)


def test_observed_only_draft_cannot_import_unused_access_or_guess_evidence(example):
    from testos_cli.project_scan import fingerprint
    from testos_cli.spa_flow import intent_inputs, observation_bundle, rebuild

    grant, _, obs, proposal, facts = example
    facts["login"] = grant.login.model_dump(mode="json", exclude_none=True)
    facts["screen"] = grant.login.path
    facts["wire"]["body"] = fingerprint(grant.changes)
    facts["storage"]["match"] = dict(table="things", columns=dict(ink="ink"))
    obs["offer"]["buttons"]["b3"] = "Dismiss"
    profile, score = generate(grant, obs, proposal, facts, True, observed_only=True)
    assert set(profile.labels) == {"Ink", "Accept"}
    assert profile.reads == ["/things/2"]
    assert profile.login == grant.login
    assert score["external"] == 4
    packet = observation_bundle(obs, proposal, facts, True)
    goal = intent_inputs(grant)
    assert rebuild(packet, goal, observed_only=True) == profile
    with pytest.raises(ValueError):
        rebuild(packet, goal)
    for override in [
        dict(reads=["/new"]),
        dict(labels=["Dismiss"]),
        dict(changes={"ink": "Amber"}),
    ]:
        with pytest.raises(ValueError):
            rebuild(packet, goal | override, observed_only=True)
    for key in ("match", "body"):
        bad = deepcopy(packet)
        del bad["facts"]["storage" if key == "match" else "wire"][key]
        with pytest.raises(ValueError):
            rebuild(bad, goal, observed_only=True)
    for required in [
        dict(tables=["things", "related"]),
        dict(refresh="/renew"),
        dict(suppress=["/ignore"]),
    ]:
        with pytest.raises(ValueError):
            generate(
                grant.model_copy(update=required), obs, proposal, facts, True, observed_only=True
            )
    proposal["columns"]["ink"] = "different"
    with pytest.raises(ValueError):
        rebuild(packet, goal, observed_only=True)
