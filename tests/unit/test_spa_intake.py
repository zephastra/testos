"""First observation has no preselected controls, record ID or credential keys."""

import json
from types import SimpleNamespace

import pytest
from testos_cli.spa import Boundary, events
from testos_cli.spa_intake import bind, confirmed_login
from testos_cli.spa_journal import Stream
from testos_cli.spa_setup import match_record
from testos_cli.spa_storage import capture
from testos_contracts.spa import SpaIntake


@pytest.fixture
def scope():
    return SpaIntake(
        sign_in="/access",
        login_path="/session",
        role="operator",
        page="/editor",
        method="PATCH",
        endpoint="/resource",
        status=200,
        assets="/static",
        tables=["items"],
        reads=["/resource"],
        labels=["Color", "Size", "Confirm", "Close"],
        before={"tone": "Blue", "extent": "Small"},
        changes={"tone": "Gray"},
    )


def test_intake_cannot_arm_or_preload_answers(scope):
    ev = events()
    boundary = Boundary("http://127.0.0.1:4567", scope, ev)
    with pytest.raises(ValueError):
        boundary.arm()
    stopped = []
    boundary.armed = True
    boundary.handle(
        SimpleNamespace(
            request=SimpleNamespace(
                url=boundary.origin + scope.endpoint, method=scope.method, redirected_from=None
            ),
            abort=lambda: stopped.append(True),
        )
    )
    assert stopped == [True] and len(ev["denied"]) == 1 and not ev["writes"]
    for key, val in (
        ("sample", 1),
        ("login", {}),
        ("submit", "Confirm"),
        ("unchanged", ["extent"]),
    ):
        with pytest.raises(ValueError):
            SpaIntake.model_validate(scope.model_dump() | {key: val})
    raw = scope.model_dump()
    raw.pop("method")
    with pytest.raises(ValueError):
        SpaIntake.model_validate(raw)


def test_login_shape_and_click_are_checked_against_owner_grants(scope):
    shape = dict(path="/session", identity="email", password_key="pw")
    for change in [
        dict(path="/other"),
        dict(identity="pw"),
        dict(option=["mode", "cookie"]),
        dict(value="ignored"),
    ]:
        with pytest.raises(ValueError):
            confirmed_login(scope, shape | change)
    facts = dict(sample=71, login=shape)
    obs = dict(
        proof=dict(tone="f2", extent="f1"), offer=dict(buttons=dict(b2="Confirm", b5="Close"))
    )
    choice = dict(fields=dict(tone="f2"), submit="b2")
    result = bind(scope, facts, obs, choice, "Confirm")
    assert result.sample == 71 and result.unchanged == ["extent"]
    assert result.login.identity == "email" and result.login.password_key == "pw"
    for bad in (dict(submit="b5"), dict(fields=dict(tone="f1")), dict(fields={})):
        with pytest.raises(ValueError):
            bind(scope, facts, obs, choice | bad, "Confirm")
    obs["offer"]["buttons"]["b6"] = "Confirm"
    with pytest.raises(ValueError):
        bind(scope, facts, obs, choice, "Confirm")


def test_record_identity_needs_one_matching_api_object_and_db_row(scope):
    schema = dict(items=dict(primary="pk", references=[]))
    rows = dict(items=[dict(pk=71, size="Small", color="Blue")])
    public = dict(pk=71, tone="Blue", extent="Small")
    binding, _, pk = match_record(scope, dict(nested=public), schema, rows)
    assert pk == 71 and binding["columns"] == dict(tone="color", extent="size")
    for api in (dict(one=public, two=public), public | dict(pk=70), public | dict(tone="Red")):
        with pytest.raises(ValueError):
            match_record(scope, api, schema, rows)


def test_rows_journal_and_catalog_share_one_snapshot(scope):
    meta = dict(
        items=dict(
            keys=[["p", 1, "pk", None, None, None]], columns=dict(pk="integer", color="text")
        )
    )
    streams = dict(
        history=Stream(table="log", order="id", where=("kind", "change"), columns=["item"])
    )
    batch = dict(
        catalog=meta,
        records=dict(items=[dict(pk=71, color="Blue")]),
        journal=dict(history=[dict(id="7", item="71")]),
    )
    statements = []

    def sql(stmt):
        statements.append(stmt)
        assert "REPEATABLE READ READ ONLY" in stmt
        if "LIMIT 33" not in stmt:
            return json.dumps(meta)
        assert 'public."items"' in stmt and 'public."log"' in stmt and "pg_constraint" in stmt
        assert stmt.count("BEGIN ") == stmt.count("COMMIT;") == 1
        return json.dumps(batch)

    _, rows, journal = capture(sql, scope, None, streams)
    assert len(statements) == 2 and rows == batch["records"] and journal == {"history": [["71"]]}
    batch["catalog"] = dict(
        items=meta["items"] | dict(columns=dict(pk="integer", color="character varying"))
    )
    with pytest.raises(ValueError, match="schema changed"):
        capture(sql, scope, None, streams)
    batch["catalog"] = meta
    batch["journal"] = {}
    with pytest.raises(ValueError, match="Missing journal"):
        capture(sql, scope, None, streams)
