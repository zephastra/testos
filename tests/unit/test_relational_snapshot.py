import json

import pytest
from testos_cli import connection
from testos_cli import relational_snapshot as db
from testos_cli.agent_proposal import propose
from testos_cli.local_retest import write


@pytest.mark.parametrize("engine", ["postgresql", "mysql"])
def test_projection_diff_and_replay(tmp_path, engine):
    source = tmp_path / "project"
    source.mkdir()
    connection.start(tmp_path / "connection", source)
    link = connection.operator(tmp_path / "connection")
    projection = "sample.testos-db.json"
    doc = dict(
        format=db.FORMAT,
        engine=engine,
        tables=dict(
            groups=dict(columns=["code"], rows=[dict(code="N")]),
            entries=dict(
                columns=["id", "group", "total"],
                rows=[
                    dict(id="1", group="N", total="123.4567890123456789012"),
                    dict(id="2", group="N", total=None),
                ],
            ),
        ),
    )
    for directory in ("before", "first", "repeat"):
        target = source / directory
        target.mkdir()
        write(target / projection, doc)
        doc["tables"]["entries"]["rows"].reverse()
    replay = source / "repeat" / projection
    original = replay.read_text()
    replay.write_text(original.replace("6789012", "6789013"))
    draft = propose(
        source,
        "state",
        reference="before",
        candidate="first",
        repeated="repeat",
        database=projection,
        table_key=["groups.code", "entries.group", "entries.id"],
        save=True,
    )
    assert draft["saved"]

    def execute(retry):
        digest = connection.publish(link, None, retry, None, False)["approval_digest"]
        connection.publish(link, None, retry, digest, False)
        assert link.inspect()["check"] == "state-check/3"
        return link.run()

    failed = execute(False)
    assert failed["gate"] == "BLOCK"
    assert sum(t["changed"] for t in failed["database"]["tables"]) == 0
    assert sum(t["changed"] for t in failed["replay"]["database"]["tables"]) == 1
    assert "123." not in json.dumps(failed) and "entries" not in json.dumps(failed)
    replay.write_text(original)
    assert execute(True)["gate"] == "PASS"
    assert link.inspect_project()["history"]["total_regressions"] == 1
    replay.write_text(original.replace('"id": "2"', '"id": "1"'))
    assert execute(True)["gate"] == "INCONCLUSIVE"


def test_query_is_bounded_and_explicit():
    for engine in db.ENGINES:
        query = db.statement(engine, ["lines.amount", "lines.id", "notes.id"])
        assert query.count("LIMIT 50001") == 2 and "SELECT *" not in query
        for bad in ("foo.*", "a.b;c", "table..b", "users.id--", "name", "1.col"):
            with pytest.raises(ValueError):
                db.statement(engine, [bad])
        with pytest.raises(ValueError):
            db.statement(engine, ["a.id", "a.id"])
