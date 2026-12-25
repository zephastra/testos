"""The setup draft has no write authority. Every independently derived binding must agree."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from testos_cli.local_retest import write
from testos_cli.spa import sha
from testos_cli.spa_setup import (
    LearnedSite,
    compile_review,
    locate,
    offer,
    project,
    review,
    unpack,
)
from testos_cli.spa_storage import snapshot
from testos_contracts.spa import SpaSetup


@pytest.fixture()
def sample():
    setup = SpaSetup.model_validate_json(
        json.dumps(
            dict(
                login=dict(path="/session", identity="name", password_key="pass"),
                role="editor",
                page="/edit/9",
                endpoint="/row/9",
                status=200,
                labels=["Ink", "Press"],
                submit="Press",
                reads=["/row/9"],
                assets="/static",
                tables=["locations", "stocks"],
                sample=9,
                changes=dict(ink="Black"),
                unchanged=["format"],
            )
        )
    )
    tables = {
        "stocks": {
            "columns": dict(pk="integer", area="integer", shade="text", size="text"),
            "keys": [
                ["p", 1, "pk", None, None, None],
                ["f", 1, "area", "public", "locations", "pk"],
            ],
        },
        "locations": {
            "columns": dict(pk="integer", code="text"),
            "keys": [["p", 1, "pk", None, None, None]],
        },
    }
    rows = {
        "locations": [dict(pk=11, code="ABC"), dict(pk=15, code="DEF")],
        "stocks": [
            dict(pk=8, area=11, shade="Gold", size="M"),
            dict(pk=9, area=11, shade="Red", size="S"),
        ],
    }
    api = dict(item=dict(reply=dict(pk=9, area=11, format="S", ink="Red")))
    return setup, tables, rows, api


def fake_sql(tables, rows):
    def query(statement):
        assert "READ ONLY" in statement
        if "pg_constraint" in statement and "LIMIT 33" not in statement:
            assert "'locations','stocks'" in statement
            return json.dumps(tables)
        assert "LIMIT 33" in statement and '"stocks"' in statement
        return json.dumps(dict(catalog=tables, records=rows, journal={}))

    return query


def test_matching_does_not_require_identical_names_or_column_order(sample):
    setup, tables, rows, api = sample
    schema, data = snapshot(fake_sql(tables, rows), setup)
    binding, before = locate(setup, api, schema, data)
    assert binding["table"] == "stocks"
    assert binding["path"] == ["item", "reply"]
    assert binding["columns"] == dict(format="size", ink="shade")
    assert unpack(setup, binding, api) == before == dict(ink="Red", format="S")
    values, stable = project(setup, binding, schema, data)
    assert before == values
    rows["stocks"][1]["shade"] = "Black"
    values, after = project(setup, binding, schema, rows)
    assert before | setup.changes == values and stable == after
    for table, index, key, value in [
        ("stocks", 1, "area", 15),
        ("stocks", 0, "shade", "Black"),
        ("locations", 0, "code", "XYZ"),
    ]:
        altered = deepcopy(rows)
        altered[table][index][key] = value
        assert project(setup, binding, schema, altered)[1] != stable
    api["item"]["reply"]["area"] = 15
    with pytest.raises(ValueError):
        unpack(setup, binding, api)


@pytest.mark.parametrize("case", ["ambiguous", "mismatch", "duplicate", "changed_key", "foreign"])
def test_do_not_guess_bindings(sample, case):
    setup, tables, rows, api = sample
    schema, data = snapshot(fake_sql(tables, rows), setup)
    if case == "ambiguous":
        api["second"] = api["item"]
    elif case == "duplicate":
        data["stocks"][1]["other"] = "Red"
    elif case == "changed_key":
        api["item"]["reply"]["pk"] = 8
    elif case == "foreign":
        api["item"]["reply"]["area"] = 15
    else:
        api["item"]["reply"]["ink"] = "Blue"
    with pytest.raises(ValueError):
        locate(setup, api, schema, data)


@pytest.mark.parametrize(
    "case", ["sensitive", "too_many", "composite", "outside", "missing", "orphan"]
)
def test_refuse_unapproved_snapshot(sample, case):
    setup, tables, rows, _ = sample
    if case == "sensitive":
        tables["stocks"]["columns"]["password_hash"] = "text"
    elif case == "too_many":
        rows["stocks"] *= 17
    elif case == "composite":
        tables["stocks"]["keys"][0][1] = 2
    elif case == "outside":
        tables["stocks"]["keys"][1][4] = "private"
    elif case == "missing":
        del tables["locations"]
    else:
        rows["stocks"][1]["area"] = 99
    with pytest.raises(ValueError):
        snapshot(fake_sql(tables, rows), setup)


def test_offline_preview_and_selection_drift(sample, tmp_path, monkeypatch):
    setup, tables, rows, api = sample
    lab = SimpleNamespace(
        origin="http://127.0.0.1:8765",
        seed="baseline",
        binding="fixture",
        sql=fake_sql(tables, rows),
        extra_checks=lambda: {},
    )
    site = LearnedSite(lab, setup, "user", "ephemeral", "private")
    monkeypatch.setattr(site, "fetch", lambda: api)
    plan = site.learn({})
    assert sha(site.database()[1]["preserved"]) == plan.projections["preserved"][0]
    obs = dict(
        proof=dict(ink="f0", format="f1"),
        offer=dict(
            fields=[dict(id="f0", label="Ink"), dict(id="f1", label="Format")],
            buttons={"b1": "Press"},
            change=["ink"],
        ),
    )
    packet = json.dumps(offer(obs, site.learned))
    assert all(word not in packet for word in ("ephemeral", "private", "Red", "Black", "/row/"))
    study = dict(
        plan=plan.model_dump(mode="json"),
        profile=setup.model_dump(mode="json"),
        source="version",
        learned=site.learned,
        observation=obs,
        binding=site.binding,
    )
    proposal = dict(table="stocks", columns=dict(ink="shade"), fields=dict(ink="f0"), submit="b1")
    draft = compile_review(study, proposal)
    write(tmp_path / "study.json", study)
    (tmp_path / "setup").mkdir()
    write(tmp_path / "setup/proposal.json", proposal)
    write(tmp_path / "draft.json", draft)
    assert review(tmp_path) == draft
    for change in [
        dict(table="locations"),
        dict(columns=dict(ink="size")),
        dict(write=True),
        dict(fields=dict(ink="f1")),
        dict(submit="b2"),
    ]:
        with pytest.raises(ValueError):
            compile_review(study, proposal | change)
    (tmp_path / "draft.json").write_text(json.dumps(draft | dict(order=[])), encoding="utf8")
    with pytest.raises(ValueError):
        review(tmp_path)
    changed = deepcopy(site.learned["schema"])
    changed["stocks"]["columns"]["new"] = "integer"
    with pytest.raises(ValueError):
        project(setup, site.learned, changed, rows)
