"""Local-only adapter for one synthetic score change from a reviewed JavaScript client."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from testos_cli.form_adapter import serve


def make_app(database: Path, role: str) -> Any:
    def app(env: dict[str, Any], start: Any) -> list[bytes]:
        assert role == "editor"
        with closing(sqlite3.connect(database)) as db:
            total = db.execute("SELECT SUM(score) FROM samples").fetchone()[0]
            if env["REQUEST_METHOD"] == "POST":
                assert env["PATH_INFO"] == "/samples" and env["CONTENT_TYPE"] == "application/json"
                payload = json.loads(env["wsgi.input"].read())
                assert payload == {"score": 7, "note": "TestOSSample"}
                db.execute("INSERT INTO samples VALUES (3,?)", (payload["score"],))
                db.commit()
                start("201 Created", [])
                return [b""]
            if env["PATH_INFO"] == "/summary":
                start("200 OK", [("Content-Type", "application/json")])
                return [json.dumps({"stats": {"sum": total}}).encode()]
            if env["PATH_INFO"] == "/home":
                start("200 OK", [("Content-Type", "text/html")])
                return [
                    b'<a data-testid="create" href="/new">New</a>'
                    b'<a data-testid="overview" href="/overview">Overview</a>'
                ]
            if env["PATH_INFO"] == "/overview":
                start("200 OK", [("Content-Type", "text/html")])
                return [f'<output data-testid="counted">{total}</output>'.encode()]
            assert env["PATH_INFO"] == "/new"
            start("200 OK", [("Content-Type", "text/html")])
            return [
                f'<!doctype html><div id="root" data-total="{total}"></div>'
                '<script src="/_testos/client.js"></script>'.encode()
            ]

    return app


if __name__ == "__main__":
    serve(make_app)
