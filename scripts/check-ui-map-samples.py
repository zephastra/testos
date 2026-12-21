"""Optional offline pilot with three existing upstream fixtures. No install or external origin."""

import asyncio
import json
import re
import sqlite3
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1] / "work"
SAMPLES = ROOT / "w4-samples"
DS = ROOT / "w58/datasette-env"
Files = dict[str, bytes]


async def table(path: Path) -> None:
    from importlib.metadata import version

    from datasette.app import Datasette

    assert version("datasette") == "0.65.1"
    with sqlite3.connect(path) as conn:
        conn.executescript("CREATE TABLE colors(label TEXT); INSERT INTO colors VALUES ('cyan');")
    conn.close()
    response = await Datasette([str(path)]).client.get("/example/colors")
    assert response.status_code == 200 and "cyan" in response.text
    # The UI driver disallows query strings, including the single cache key.
    html, count = re.subn(r"/-/static/app\.css\?[a-zA-Z0-9]+", "/-/static/app.css", response.text)
    assert count == 1
    sys.stdout.buffer.write(html.encode("utf8"))


def django_login() -> Files:
    import secrets

    base = SAMPLES / "admin-deps"
    sys.path.insert(0, str(base))
    import django
    from django.conf import settings

    assert django.get_version() == "5.2.20"
    settings.configure(
        SECRET_KEY=secrets.token_hex(),
        STATIC_URL="/static/",
        INSTALLED_APPS=["django.contrib." + n for n in ("admin", "auth", "contenttypes")],
        TEMPLATES=[dict(BACKEND="django.template.backends.django.DjangoTemplates", APP_DIRS=True)],
        ROOT_URLCONF=__name__,
        USE_I18N=False,
    )
    django.setup()
    from django.contrib import admin
    from django.contrib.admin.forms import AdminAuthenticationForm
    from django.template.loader import render_to_string
    from django.urls import path

    global urlpatterns
    urlpatterns = [path("admin/", admin.site.urls)]
    html = render_to_string(
        "admin/login.html",
        dict(form=AdminAuthenticationForm(), title="Login", csrf_token="NOTPROVIDED"),
    )
    static = base / "django/contrib/admin/static"
    files = {
        "/static/" + name: (static / name).read_bytes()
        for name in re.findall(r"/static/(admin/(?:js|css)/[a-z_.]+)", html)
    }
    return {"/admin/login/": html.encode(), **files}


def sources(folder: Path) -> dict[str, Files]:
    store = SAMPLES / "storefront"
    static = DS / "Lib/site-packages/datasette/static"
    return {
        "django": django_login(),
        "datasette": {
            "/example/colors": subprocess.check_output(
                [DS / "Scripts/python.exe", "-I", "-B", __file__, "table", folder / "example.db"],
                timeout=30,
            ),
            "/-/static/app.css": (static / "app.css").read_bytes(),
            "/-/static/table.js": (static / "table.js").read_bytes(),
        },
        "vuex": {
            "/": (store / "index.html").read_bytes(),
            **{
                "/" + name: (store / name).read_bytes()
                for name in ("global.css", "__build__/shared.js", "__build__/shopping-cart.js")
            },
        },
    }


def pilot(folder: Path, name: str, files: Files) -> list[dict]:
    from testos_cli.ui_map import load_map, propose, summary
    from testos_cli.ui_tour import execute, pin_map
    from testos_gui.tour import Tour

    path, *assets = files
    writes: list[str] = []

    class Site(BaseHTTPRequestHandler):
        def do_POST(self):
            writes.append("write")
            self.send_error(405)

        def do_GET(self):
            if self.path not in files:
                self.send_error(404)
                return
            mime = {".css": "text/css", ".js": "application/javascript"}.get(
                Path(self.path).suffix, "text/html"
            )
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.end_headers()
            self.wfile.write(files[self.path])

        def log_message(self, fmt, *args):
            pass

    rows = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            plan, _ = pin_map(
                Tour(
                    origin=f"http://127.0.0.1:{server.server_port}",
                    pages=[path],
                    assets=assets,
                    discover=True,
                    explore="state-v1",
                    data_revision=name + "-fixture-v1",
                )
            )
            for attempt in range(2):
                run, _, sha = execute(plan, folder / name, "")
                plan, evidence = load_map(run, sha)
                row = dict(**summary(evidence), run=run.name, sha=sha)
                rows.append(row)
                print(name, row, flush=True)
                assert not writes and row["coverage"]["loaded"] == 1
                if attempt or row["gaps"]:
                    break
                choices = [
                    json.loads(c) for c in evidence["runs"][0]["nodes"][0]["state"]["candidates"]
                ]
                if any(c.get("expect") == "restore" for c in choices):
                    plan, _ = propose(plan, evidence, "checks")
                elif name == "vuex" and any(c.get("kind") == "button" for c in choices):
                    # Opt in to one in-memory cart change in this isolated upstream example only.
                    op = next(c for c in choices if c.get("kind") == "button")
                    plan = Tour.model_validate(dict(plan.model_dump(), toggles=[op]))
                else:
                    break
        finally:
            server.shutdown()
    return rows


if __name__ == "__main__":
    if sys.argv[1] == "table":
        asyncio.run(table(Path(sys.argv[2])))
    else:
        target = Path(sys.argv[1]).resolve()
        target.mkdir()
        results = {name: pilot(target, name, files) for name, files in sources(target).items()}
        (target / "review.json").write_text(json.dumps(results, indent=2), encoding="utf8")
        if any(
            len(rows) != 2
            or not rows[-1]["coverage"]["verified"]
            or any(r["gaps"] or r["findings"] for r in rows)
            for rows in results.values()
        ):
            raise SystemExit("Further review required. Keep the original runs.")
