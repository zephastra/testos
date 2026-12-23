"""Isolated public text example, with an independent, server-issued key."""

import json
import sqlite3
import sys
from contextlib import closing
from html import escape
from urllib.parse import parse_qsl

FAULT = "none"


def app(db: sqlite3.Connection, method: str, path: str, data: dict[str, str]) -> tuple[int, str]:
    assert (
        path in ("/notes", "/add", "/menu", "/more")
        or path.startswith("/change/")
        or path.startswith("/drop/")
    )
    if method == "POST":
        if path == "/add":
            db.execute("INSERT INTO notes(content) VALUES(?)", (data["memo"],))
        elif path.startswith("/change/"):
            key = int(path.split("/")[-1])
            if FAULT != "silent":
                db.execute("UPDATE notes SET content=? WHERE ref=?", (data["memo"], key))
            if FAULT == "other":
                db.execute("UPDATE notes SET content='side effect' WHERE ref=5")
        elif path.startswith("/drop/"):
            assert not data
            db.execute("DELETE FROM notes WHERE ref=?", (int(path.split("/")[-1]),))
        db.commit()
        return 303, ""
    records = dict(db.execute("SELECT ref,content FROM notes"))
    if path == "/menu":
        return 200, '<a href="/more">Options</a>'
    if path == "/more":
        return 200, '<a href="/add">Create</a>'
    if path == "/notes":
        if FAULT == "read":
            db.execute("UPDATE notes SET content='changed' WHERE ref=5")
            db.commit()
        result = '<a href="/add">New</a><ul>'
        if FAULT == "indirect":
            result = result.replace("/add", "/menu")
        for key, value in records.items():
            if FAULT == "display" and key != 5:
                value = "unsaved"
            result += f'<li><a href="/change/{key}">Edit</a><div>{escape(value)}</div></li>'
        return 200, result + "</ul>"
    prefix = ""
    if FAULT == "moved" or (FAULT == "drift" and len(records) > 1):
        prefix = '<form method="get"><button>More</button></form>'
    if FAULT == "hidden":
        prefix = '<input type="hidden" form="editor" name="extra">'
    key = 0 if path == "/add" else int(path.split("/")[-1])
    editor = (
        '<form id="editor" method="post"><input required minlength="8" maxlength="11" '
        f'name="memo" value="{escape(records.get(key, ""))}"><button>Store</button></form>'
    )
    if key:
        editor += f'<form method="post" action="/drop/{key}"><button>Remove</button></form>'
    return 200, prefix + editor


if __name__ == "__main__":
    request = json.load(sys.stdin)
    assert request["role"] == "writer"
    with closing(sqlite3.connect(request["database"])) as conn:
        status, body = app(
            conn, request["method"], request["path"], dict(parse_qsl(request["body"]))
        )
    print(json.dumps(dict(status=status, media="text/html", body=body)))
