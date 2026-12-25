"""Isolated upstream launchers. Only the listed pages and static files are served."""

import json
import mimetypes
import re
import sqlite3
import sys
import time
from contextlib import closing
from importlib.metadata import version
from pathlib import Path

from werkzeug.serving import WSGIRequestHandler, make_server
from werkzeug.test import Client
from werkzeug.wrappers import Response

# Set before running TestOS, from the upstream routes. Count only confirmed 200 HTML.
REFERENCES = {
    "trac": [
        "/wiki",
        "/timeline",
        "/roadmap",
        "/report",
        "/query",
        "/search",
        "/about",
        "/prefs",
        "/wiki/WikiStart",
        "/wiki/TitleIndex",
    ],
    "sqlite": ["/", "/items/", "/items/content/", "/items/query/", "/items/export/", "/query/"],
    "white": ["/"],
}
STATIC = {"trac": "/chrome/common/", "sqlite": "/static/", "white": "/"}
EXTENSIONS = {
    ".js",
    ".css",
    ".svg",
    ".png",
    ".woff2",
    ".woff",
    ".ico",
    ".webmanifest",
    ".ttf",
    ".jpg",
}


def application(name, directory, assets, configured):
    if name == "sqlite":
        from sqlite_web import sqlite_web as web

        assert version("sqlite-web") == "0.8.2"
        dbfile = directory / "catalog.sqlite"
        with closing(sqlite3.connect(dbfile)) as db:
            db.executescript(
                "CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT, units INTEGER);"
                "INSERT INTO items VALUES(1,'Sample',2),(2,'Other',5);"
            )
        web.app.config.update(ENABLE_LOAD=False, ENABLE_FILESYSTEM=False, BLOB_AS_BASE64=False)
        web.initialize_app([str(dbfile)], read_only=True)
        return web.app
    if name == "trac":
        from trac.env import Environment
        from trac.web.main import dispatch_request

        assert version("Trac") == "1.6"
        path = str(directory / "tickets")
        options = [("project", "name", "Trial")]
        if configured:
            options.append(("header_logo", "src", "common/trac_banner.png"))
        env = Environment(path, create=True, options=options)
        env.shutdown()

        def trac(environ, start):
            environ["trac.env_path"] = path
            return dispatch_request(environ, start)

        return trac

    def serve(environ, start):
        url = environ["PATH_INFO"]
        file = (assets / ("index.html" if url == "/" else url[1:])).resolve()
        if file.is_relative_to(assets) and file.is_file():
            mime = mimetypes.guess_type(file.name)[0]
            if file.suffix == ".js":
                mime = "application/javascript"
            return Response(file.read_bytes(), content_type=mime)(environ, start)
        return Response(status=404)(environ, start)

    return serve


class Quiet(WSGIRequestHandler):
    def log(self, *args, **kwargs):
        pass


def launch(name, directory, assets, port, configured):
    start_time = time.monotonic()
    directory.mkdir()
    app = application(name, directory, assets, configured)
    pages = REFERENCES[name]
    policy = STATIC[name]

    def limited(env, start):
        path = env["PATH_INFO"]
        static = (
            path.startswith(policy)
            and (
                Path(path).suffix in EXTENSIONS
                or (configured and name == "trac" and path == "/chrome/common/extlink.gif")
            )
            and re.fullmatch(r"/[a-zA-Z0-9_/.-]+", path)
            and ".." not in path
        )
        if (
            env["REQUEST_METHOD"] != "GET"
            or env["QUERY_STRING"]
            or (path not in pages and not static)
        ):
            return Response(status=403)(env, start)
        return app(env, start)

    with make_server("127.0.0.1", port, limited, request_handler=Quiet) as server:
        client = Client(limited, Response, use_cookies=False)
        reference = {}
        for path in pages:
            with client.get(path, base_url=f"http://127.0.0.1:{server.server_port}") as response:
                reference[path] = response.status_code if response.mimetype == "text/html" else 0
        info = dict(
            name=name,
            port=server.server_port,
            reference=reference,
            setup_seconds=round(time.monotonic() - start_time, 2),
        )
        print(json.dumps(info), flush=True)
        if port >= 0:
            server.serve_forever()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    launch(
        sys.argv[1],
        Path(sys.argv[2]).resolve(),
        Path(sys.argv[3]).resolve(),
        int(sys.argv[4]),
        "configured" in sys.argv[5:],
    )
