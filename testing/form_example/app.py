"""Offline WSGI example. This file only receives the disposable copy selected by TestOS."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from testos_cli.form_adapter import serve

FAULT = "none"


def make_app(database: Path, role: str) -> Any:
    def application(env: dict[str, Any], start: Any) -> list[bytes]:
        path = env["PATH_INFO"]
        method = env["REQUEST_METHOD"]
        assert role == "editor"
        with closing(sqlite3.connect(database)) as db:
            rows, total = db.execute("SELECT count(*), sum(score) FROM samples").fetchone()
            if path == "/home" and method == "GET":
                start("200 OK", [("Content-Type", "text/html")])
                link = "/unexpected" if FAULT == "wrong_link" else "/new"
                markup = f"""<a data-testid="create" href="{link}">New</a>
                  <a data-testid="overview" href="/overview">Overview</a>"""
                if FAULT == "ambiguous":
                    markup += '<a data-testid="overview" href="/overview">More</a>'
                return [markup.encode()]
            if path == "/overview" and method == "GET":
                start("200 OK", [("Content-Type", "text/html")])
                if FAULT == "lost_view" and rows > 2:
                    return [b"<p>Loading</p>"]
                value = 5 if FAULT == "old_view" else total
                return [f'<output data-testid="counted">{value}</output>'.encode()]
            if path == "/new" and method == "GET":
                value = 5 if FAULT == "stale_ui" else total
                markup = f"""<!doctype html><title>Samples</title>
                <output data-testid="sum">{value}</output>
                <form id="add" action="/samples" method="post">
                  <label>Score <input type="number" min="1" max="9" name="score"></label>
                  <label>Note <input name="note"></label>
                  <button type="submit">Save</button>
                </form>"""
                if FAULT == "extra_input":
                    markup = markup.replace("</form>", '<input type="hidden" name="other"></form>')
                if FAULT == "redirect":
                    markup = markup.replace(
                        'action="/samples"', 'action="https://example.invalid/"'
                    )
                start("200 OK", [("Content-Type", "text/html")])
                return [markup.encode()]
            if path == "/summary" and method == "GET":
                value = 5 if FAULT == "stale_api" else total
                if FAULT == "missing" and rows > 2:
                    value = None
                if FAULT == "dirty_get":
                    db.execute("UPDATE samples SET score=0")
                    db.commit()
                start("200 OK", [("Content-Type", "application/json")])
                return [json.dumps({"stats": {"sum": value}}).encode()]
            assert method == "POST" and path == "/samples"
            data = parse_qs(env["wsgi.input"].read().decode())
            assert data["note"] == ["TestOSSample"]
            if FAULT != "false_success":
                db.execute("INSERT INTO samples VALUES(3,?)", (int(data["score"][0]),))
                if FAULT == "swap":
                    db.execute("UPDATE samples SET score=5-score WHERE id IN (1,2)")
                if FAULT == "duplicate":
                    db.execute("INSERT INTO samples VALUES(4,0)")
                db.commit()
            if FAULT == "lost_response":
                raise RuntimeError("No acknowledgement")
            start("201 Created", [("Content-Type", "text/plain")])
            return [b"OK"]

    return application


if __name__ == "__main__":
    serve(make_app)
