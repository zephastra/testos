"""A scripted control for sqlite-web, separate from general discovery and UI verdicts.

No network listener. Only the newly inserted row in a disposable copy can be changed.
"""

import json
import os
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs
from uuid import uuid4

from playwright.sync_api import sync_playwright
from testos_cli.local_fixture import Fixture, create

BASE = [(1, "Sample", 2), (2, "Other", 5)]
ROOT = "http://127.0.0.1:18365"
LIST = "/items/content/"


def rows(file):
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT id,name,units FROM items ORDER BY id").fetchall()


def exercise(browser, web, fixture, record, interrupt):
    client = web.app.test_client()
    key = web.key_encode([3])
    steps = [
        ("/items/insert/", {"name": "TrialRow", "units": "7"}, 7),
        (f"/items/update/{key}/", {"units": "9"}, 9),
        (f"/items/delete/{key}/", {}, None),
    ]
    ctx = browser.new_context(offline=True, service_workers="block")
    ctx.route_web_socket("**/*", lambda ws: ws.close())
    page = ctx.new_page()
    page.set_default_timeout(5500)
    approved = None
    before = BASE

    def forward(route):
        nonlocal approved
        req = route.request
        path = req.url.removeprefix(ROOT)
        reading = path in (LIST, LIST + "?page=last", current) or re.fullmatch(
            r"/static/[\w/.-]+\.(?:css|js|png|ico)", path
        )
        if req.method == "GET" and reading:
            res = client.get(path)
        elif (
            approved
            and path == approved
            and req.method == "POST"
            and parse_qs(req.post_data or "", keep_blank_values=True) == payload
            and rows(fixture.work) == before
        ):
            approved = None
            res = client.post(
                path, data=req.post_data or "", content_type="application/x-www-form-urlencoded"
            )
            record["posts"].append(res.status_code)
        else:
            record["denied"].append(req.method)
            route.abort()
            return
        headers = {"Content-Type": res.content_type}
        if res.status_code == 302:
            if res.location not in (LIST, LIST + "?page=last"):
                route.abort()
                return
            # Playwright cannot intercept a redirected request when the browser is offline.
            # Follow only the checked redirect in the same WSGI client.
            res = client.get(res.location)
            headers["Content-Type"] = res.content_type
        route.fulfill(status=res.status_code, headers=headers, body=res.get_data())

    ctx.route("**/*", forward)
    try:
        for current, fields, units in steps:
            assert page.goto(ROOT + current).status == 200
            payload = {}
            for name, value in fields.items():
                field = page.locator("#id_" + name)
                if not field.is_enabled():
                    page.locator(f'[name="chk_{name}"]').check()
                field.fill(value)
                payload[name] = [value]
                payload["chk_" + name] = ["on"]
            approved = current
            page.locator(f'form[action="{current}"] button[type="submit"]').click()
            page.wait_for_load_state()
            assert approved is None and record["posts"][-1] == 302
            assert page.goto(ROOT + LIST).status == 200
            view = page.locator("tbody tr").filter(has_text="TrialRow")
            expected = BASE + ([(3, "TrialRow", units)] if units is not None else [])
            actual = rows(fixture.work)
            visible = (
                view.count() == 0
                if units is None
                else (
                    view.count() == 1
                    and str(units) in [t.strip() for t in view.locator("td").all_text_contents()]
                )
            )
            record["steps"].append(
                dict(
                    action=current.split("/")[2],
                    page_matches=visible,
                    storage_matches=actual == expected,
                    rows=len(actual),
                )
            )
            assert visible and actual == expected
            before = expected
            if interrupt:
                record["interruption"] = "after insert"
                break
    finally:
        ctx.close()


def main(root):
    root.mkdir()
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "fixtures")
    sys.path.append(str(root.parent / "env/Lib/site-packages"))
    from sqlite_web import sqlite_web as web

    seed = root / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT, units INTEGER)")
        db.executemany("INSERT INTO items VALUES(?,?,?)", BASE)
        db.commit()
    preview = create(root, seed, "")
    fixture = Fixture(root, create(root, seed, preview["digest"])["fixture"])
    web.app.config.update(ENABLE_LOAD=False, ENABLE_FILESYSTEM=False, BLOB_AS_BASE64=False)
    web.initialize_app([str(fixture.work)], read_only=False)
    records = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for interrupt in (False, True, False):
            start = time.monotonic()
            record = dict(steps=[], posts=[], denied=[], interruption=None, complete=False)
            records.append(record)
            with fixture.exclusive():
                fixture.begin(uuid4().hex)
                try:
                    exercise(browser, web, fixture, record, interrupt)
                    record["complete"] = not interrupt
                finally:
                    record["recovery"] = fixture.restore()
                    record["verified"] = (
                        rows(seed) == rows(fixture.work) == BASE
                        and fixture.matches()
                        and not fixture.pending.exists()
                    )
                    record["elapsed"] = round(time.monotonic() - start, 2)
                    (root / "index.json").write_text(json.dumps(records, indent=2))
                    print(record, flush=True)
                    assert record["verified"]
        browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    main(Path(sys.argv[1]).resolve())
