"""Offline WSGI fixture for ordered lifecycle tests. The approved role may edit one new row."""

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
        assert role == "editor"
        path = env["PATH_INFO"]
        with closing(sqlite3.connect(database)) as db:
            total = db.execute("SELECT sum(score) FROM samples").fetchone()[0]
            if env["REQUEST_METHOD"] == "GET":
                rows = db.execute("SELECT id, score FROM samples ORDER BY id").fetchall()
                if len(rows) > 2 and (path, FAULT) in (
                    ("/overview", "page_swap"),
                    ("/summary", "api_swap"),
                ):
                    rows[0], rows[-1] = (rows[0][0], rows[-1][1]), (rows[-1][0], rows[0][1])
                if path == "/summary":
                    start("200 OK", [("Content-Type", "application/json")])
                    if FAULT == "missing_api" and total == 9:
                        return [b"{}"]
                    if FAULT == "missing_rows" and len(rows) > 2:
                        return [json.dumps({"sum": total}).encode()]
                    if FAULT == "bad_before":
                        rows.append(rows[0])
                    return [
                        json.dumps(
                            {"sum": total, "items": [{"ref": k, "amount": v} for k, v in rows]}
                        ).encode()
                    ]
                start("200 OK", [("Content-Type", "text/html")])
                if path == "/home":
                    return [
                        b'<a data-testid="add" href="/new">New</a>'
                        b'<a data-testid="edit" href="/edit">Edit</a>'
                        b'<a data-testid="remove" href="/remove">Remove</a>'
                        b'<a data-testid="overview" href="/overview">Summary</a>'
                    ]
                if path == "/overview":
                    if FAULT == "stale" and total == 9:
                        total = 12
                    body = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows)
                    return [
                        (
                            f'<output data-testid="counted">{total}</output>'
                            '<table id="entries"><thead><tr><th>ID</th><th>Value</th></tr></thead>'
                            f"<tbody>{body}</tbody></table>"
                        ).encode()
                    ]
                assert path in ("/new", "/edit", "/remove")
                extra = (
                    '<input name="score" type="number" min="1" max="9"><input name="note">'
                    if path != "/remove"
                    else ""
                )
                return [
                    f"""<output data-testid="sum">{total}</output>
                        <form id="change" action="/save{path}" method="post">
                        <input name="id" type="number">{extra}
                        <button type="submit">Confirm</button></form>""".encode()
                ]
            data = parse_qs(env["wsgi.input"].read().decode())
            key = int(data["id"][0])
            if path == "/save/remove":
                if FAULT != "skip_delete":
                    db.execute("DELETE FROM samples WHERE id=?", (key,))
            else:
                assert data["note"][0].startswith("sample")
                score = int(data["score"][0])
                if FAULT == "transform":
                    score *= 2
                if path == "/save/new":
                    db.execute("INSERT INTO samples VALUES(?,?)", (key, score))
                else:
                    assert path == "/save/edit"
                    db.execute("UPDATE samples SET score=? WHERE id=?", (score, key))
                    if FAULT == "swap":
                        db.execute("UPDATE samples SET score=5-score WHERE id IN (1,2)")
            db.commit()
            if path == "/save/edit" and FAULT == "lost":
                raise RuntimeError("Lost acknowledgment")
            start("200 OK", [("Content-Type", "text/plain")])
            return [b"OK"]

    return application


if __name__ == "__main__":
    serve(make_app)
