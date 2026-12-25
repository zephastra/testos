"""Held-out Flaskr trial. Separate read-only TestOS coverage from the scripted control."""

import hashlib
import json
import os
import secrets
import sqlite3
import sys
import tarfile
from contextlib import closing
from pathlib import Path
from threading import Thread
from time import monotonic
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from wsgiref.simple_server import WSGIRequestHandler, make_server

from compare import inventory, run
from playwright.sync_api import sync_playwright
from testos_cli.local_fixture import Fixture, create
from testos_cli.ui_map import propose
from testos_cli.ui_tour import pin_map
from testos_gui.form_scan import inspect_form
from testos_gui.tour import Tour

VERSION = "22d924701a6ae2e4cd01e9a15bbaf3946094af65"
ARCHIVE = "f745d5ccfc1e5c4ccb7f543c501936c64b5ae922ef6153626b5e26ab799037cb"
PAGES = ["/", "/create", "/1/update"]
BASE = [(1, 1, "Initial", "seed"), (2, 2, "Separate", "unchanged")]


def unpack(root):
    archive = root.parent / "flaskr-source.tar.gz"
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE:
            raise ValueError("Check the upstream release archive")
    prefix = f"flask-{VERSION}/examples/tutorial/flaskr/"
    with tarfile.open(archive) as files:
        for item in files:
            if not item.name.startswith(prefix) or not item.isfile():
                continue
            target = (root / "flaskr" / item.name[len(prefix) :]).resolve()
            if not target.is_relative_to(root / "flaskr") or item.size > 100000:
                raise ValueError("Unexpected package member")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(files.extractfile(item).read())


def contents(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT id,author_id,title,body FROM post ORDER BY id").fetchall()


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


def read_only(root, client, record):
    def site(env, start):
        path = env["PATH_INFO"]
        if (
            path not in [*PAGES, "/static/style.css"]
            or env["QUERY_STRING"]
            or env["REQUEST_METHOD"] != "GET"
        ):
            start("403 Forbidden", [])
            return []
        reply = client.get(path)
        start(reply.status, [("Content-Type", reply.content_type)])
        return [reply.get_data()]

    with make_server("127.0.0.1", 0, site, handler_class=Quiet) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assets, record["inventory"] = inventory(origin, PAGES)
            for name, pages, static in [("entry", ["/"], []), ("reviewed", PAGES, assets)]:
                plan, _ = pin_map(
                    Tour(
                        origin=origin,
                        pages=pages,
                        assets=static,
                        discover=True,
                        explore="state-v1",
                        data_revision="blog-v1",
                        depth=4,
                        max_pages=8,
                    )
                )
                row, data = run(plan, root, name)
                record["maps"].append(row)
            try:
                extra, _ = propose(plan, data, "checks")
            except ValueError:
                record["reversible"] = "NOT_RUN"
            else:
                row, _ = run(extra, root, "reversible")
                record["maps"].append(row)
        finally:
            server.shutdown()
            thread.join()


def control(client, copy, record):
    """Only the reviewed requests below can reach this throwaway application."""
    origin = "http://127.0.0.1:18497"
    grant = None
    before = BASE
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        ctx = browser.new_context(offline=True, service_workers="block")
        ctx.route_web_socket("**/*", lambda socket: socket.close())
        page = ctx.new_page()
        page.set_default_timeout(5000)

        def forward(route):
            nonlocal grant
            req = route.request
            path = urlsplit(req.url).path
            if req.url == origin + path:
                if req.method == "GET" and path in [
                    "/",
                    "/create",
                    "/3/update",
                    "/static/style.css",
                ]:
                    reply = client.get(path)
                    if reply.status_code == 200:
                        route.fulfill(body=reply.get_data(), content_type=reply.content_type)
                        return
                if (
                    req.method == "POST"
                    and grant
                    and (path, parse_qs(req.post_data or "", keep_blank_values=True)) == grant
                    and contents(copy.work) == before
                ):
                    grant = None
                    reply = client.post(
                        path,
                        data=req.post_data or "",
                        content_type="application/x-www-form-urlencoded",
                    )
                    record["posts"].append(reply.status_code)
                    assert reply.status_code == 302 and reply.location == "/"
                    route.fulfill(body="Return to index", content_type="text/plain")
                    return
            record["denied"].append(req.method)
            route.abort()

        ctx.route("**/*", forward)
        for path, title in [("/create", "Draft"), ("/3/update", "Revised"), ("/3/delete", None)]:
            assert page.goto(origin + ("/3/update" if title is None else path)).status == 200
            if path == "/create":
                try:
                    inspect_form(page)
                except ValueError:
                    record["automatic_write"] = "UNSUPPORTED"
                else:
                    raise AssertionError("Re-evaluate the automatic write contract before use")
            if title:
                page.locator("#title").fill(title)
                page.locator("#body").fill("public")
                button = page.locator("form:not([action]) input[type=submit]")
                grant = path, {"title": [title], "body": ["public"]}
            else:
                button = page.locator("form[action='/3/delete'] input[type=submit]")
                grant = path, {}
                page.once("dialog", lambda d: d.accept() if d.type == "confirm" else d.dismiss())
            button.click()
            page.wait_for_load_state()
            assert grant is None
            assert page.goto(origin + "/").status == 200
            after = BASE + ([(3, 1, title, "public")] if title else [])
            assert contents(copy.work) == after
            assert sorted(page.locator("article h1").all_text_contents()) == sorted(
                r[2] for r in after
            )
            record["control"].append(dict(rows=len(after), page=True, storage=True))
            before = after
        browser.close()


def main(root):
    started = monotonic()
    root.mkdir()
    unpack(root)
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "fixtures")
    sys.path.insert(0, str(root))
    sys.path.append(str(root.parent / "env/Lib/site-packages"))
    from flaskr import create_app

    seed = root / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript((root / "flaskr/schema.sql").read_text())
        db.executemany("INSERT INTO user VALUES(?,?,?)", [(1, "A", ""), (2, "B", "")])
        db.executemany("INSERT INTO post(id,author_id,title,body) VALUES(?,?,?,?)", BASE)
        db.commit()
    copy = Fixture(root, create(root, seed, create(root, seed, "")["digest"])["fixture"])
    app = create_app(
        dict(TESTING=True, SECRET_KEY=secrets.token_bytes(32), DATABASE=str(copy.work))
    )
    client = app.test_client()
    record = dict(version=VERSION, maps=[], control=[], posts=[], denied=[], release="UNDECIDED")
    with client.session_transaction() as session:
        session["user_id"] = 1
    with copy.exclusive():
        copy.begin(uuid4().hex)
        try:
            assert all(client.get(path).status_code == 200 for path in PAGES)
            record["startup_s"] = round(monotonic() - started, 2)
            read_only(root, client, record)
            assert copy.matches()
            control(client, copy, record)
            assert not record["denied"] and len(record["posts"]) == 3
        finally:
            record["recovery"] = copy.restore()
            record["restored"] = copy.matches()
            record["elapsed"] = round(monotonic() - started, 2)
            (root / "index.json").write_text(json.dumps(record, indent=2))
        assert record["restored"]
        print(record["automatic_write"], record["control"], record["recovery"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    main(Path(sys.argv[1]).resolve())
