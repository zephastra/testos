"""Unmodified Flaskr. This adapter provides only the isolated transport and test role."""

import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from time import monotonic

from flaskr_trial import BASE, VERSION, contents, unpack
from testos_cli.browser_case import read_case, replay, survey
from testos_cli.local_fixture import Fixture, create
from testos_contracts.browser_case import BrowserRule

ADAPTER = """
from pathlib import Path
import json, secrets, sys

root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
sys.path.append(str(root.parent/"env/Lib/site-packages"))
from flaskr import create_app

msg=json.load(sys.stdin)
assert msg["role"]=="editor"
app=create_app(dict(TESTING=True,SECRET_KEY=secrets.token_bytes(32),DATABASE=msg["database"]))
client=app.test_client()
with client.session_transaction() as session:
    session["user_id"]=1
reply=client.open(msg["path"],method=msg["method"],data=msg["body"].encode("ascii"),
                  content_type="application/x-www-form-urlencoded")
print(json.dumps(dict(status=reply.status_code,media=reply.mimetype,
                      body=reply.get_data(as_text=True) if msg["method"]=="GET" else "")))
"""


def prepare_fixture(root):
    root.mkdir()
    unpack(root)
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "records")
    (root / "harness.py").write_text(ADAPTER, encoding="utf8")
    seed = root / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript((root / "flaskr/schema.sql").read_text())
        db.executemany("INSERT INTO user VALUES(?,?,?)", [(1, "A", ""), (2, "B", "")])
        db.executemany("INSERT INTO post(id,author_id,title,body) VALUES(?,?,?,?)", BASE)
        db.execute("UPDATE sqlite_sequence SET seq=47 WHERE name='post'")
        db.commit()
    key = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    return root, key, "harness.py"


def target():
    return dict(
        source="reviewed",
        role="editor",
        entry="/",
        create="/create",
        edit="/{id}/update",
        sample=1,
        table="post",
        key="id",
    )


def prepare(root):
    # Historical scripted trials retain their original reviewed mapping and delete scope.
    return *prepare_fixture(root), BrowserRule(
        **target(), delete="/{id}/delete", fields=dict(title="title", body="body")
    )


def main(root):
    start = monotonic()
    args = prepare(root)
    _, key, _, _ = args
    seed = root / "seed.sqlite"
    copy = Fixture(root, key)
    plan = survey(*args)
    assert plan["writes"] == []
    checked = survey(*args, plan["approve"])
    print("survey", checked["status"], checked["evidence"]["gaps"], flush=True)
    assert checked["status"] == "READY"
    ref = checked["ref"]
    summary = dict(
        version=VERSION,
        fixture=key,
        source=ref,
        elapsed_setup=round(monotonic() - start, 2),
        runs=[],
    )
    previous = ""
    for _ in range(2):
        review = replay(root, ref, parent=previous)
        assert review["writes"] == ["create", "update", "delete"]
        result = replay(root, ref, review["approve"], previous)
        previous = result["ref"]
        row = read_case(root, previous)
        data = row["evidence"]
        assert copy.matches() and contents(seed) == BASE
        summary["runs"].append(
            dict(
                ref=previous,
                gate=row["status"],
                recovery=data["recovery"],
                ids=[s.get("id") for s in data["steps"]],
                ms=row["duration_ms"],
                gaps=data["gaps"],
            )
        )
        (root / "index.json").write_text(json.dumps(summary, indent=2))
        print(summary["runs"][-1], flush=True)
        assert row["status"] == "PASS" and summary["runs"][-1]["ids"] == [48] * 3


if __name__ == "__main__" and __debug__:
    main(Path(sys.argv[1]).resolve())
