"""Two additional read-only upstream controls. Run in a separate test environment."""

import asyncio
import hashlib
import json
import re
import secrets
import sqlite3
import sys
import time
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server


class Server(WSGIServer):
    request_queue_size = 128


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


def dashboard(root, variant=""):
    import django
    from django.conf import settings

    assert version("Django") == "5.2.20"
    settings.configure(
        SECRET_KEY=secrets.token_hex(32),
        INSTALLED_APPS=[
            "django.contrib." + item
            for item in ("auth", "contenttypes", "admin", "sessions", "messages", "staticfiles")
        ],
        ROOT_URLCONF=__name__,
        ALLOWED_HOSTS=["testserver"],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": root / "app.db"}},
        MIDDLEWARE=[
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.contrib.messages.middleware.MessageMiddleware",
        ],
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "APP_DIRS": True,
                "OPTIONS": {
                    "context_processors": [
                        "django.template.context_processors.request",
                        "django.contrib.auth.context_processors.auth",
                        "django.contrib.messages.context_processors.messages",
                    ]
                },
            }
        ],
        STATIC_URL="/static/",
    )
    django.setup()
    from django.contrib import admin
    from django.contrib.auth.models import Group, User
    from django.contrib.staticfiles.views import serve
    from django.core.management import call_command
    from django.test import Client
    from django.urls import path

    global urlpatterns
    urlpatterns = [
        path("admin/", admin.site.urls),
        path("static/<path:path>", serve, {"insecure": True}),
    ]
    call_command("migrate", verbosity=0)
    client = Client()
    client.force_login(User.objects.create_superuser("tester", password=None))
    group = Group.objects.create(name="Example")
    if variant == "selected":
        # Synthetic, unattached group seeded once before serving the read-only fixture.
        from django.contrib.auth.models import Permission

        group.permissions.add(Permission.objects.order_by("pk").first())
        assert group.user_set.count() == 0

    def read(route):
        response = client.get(route)
        body = b"".join(response.streaming_content) if response.streaming else response.content
        return response.status_code, response["Content-Type"], body

    if variant:
        return read, [f"/admin/auth/group/{group.pk}/change/"], "/static/admin/"
    return read, ["/admin/", "/admin/auth/group/", "/admin/auth/group/add/"], "/static/admin/"


def catalog(root, variant=""):
    from datasette.app import Datasette

    assert version("datasette") == "0.65.1"
    db = root / "example.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("create table items(id integer primary key, note text)")
        conn.execute("insert into items values(7,?)", ("" if variant == "blank" else "Sample",))
        conn.commit()
    app = Datasette(immutables=[str(db)])
    loop = asyncio.new_event_loop()
    loop.run_until_complete(app.invoke_startup())

    def read(route):
        response = loop.run_until_complete(app.client.get(route))
        return response.status_code, response.headers.get("content-type", ""), response.content

    if variant:
        return read, ["/example/items"], "/-/static/"
    return read, ["/", "/example", "/example/items", "/example/items/7"], "/-/static/"


def main(name, root, port):
    started = time.monotonic()
    root.mkdir()
    variant = next((v[5:] for v in sys.argv[5:] if v.startswith("view=")), "")
    if (
        variant
        not in {
            "dashboard": ("", "empty", "selected"),
            "catalog": ("", "full", "blank", "reduced"),
        }[name]
    ):
        raise ValueError("Unknown isolated view")
    read, paths, prefix = {"dashboard": dashboard, "catalog": catalog}[name](root, variant)
    parameter = "_nocol=note" if variant == "reduced" else ""
    suffix = "?" + parameter if parameter else ""
    reference = {}
    for route in paths:
        status, media, _ = read(route + suffix)
        reference[route] = status if media.startswith("text/html") else 0

    pins = []
    extra = None
    if "configured" in sys.argv[5:]:
        path, query, kind = "/admin/jsi18n/", "", "script"
        if name == "catalog":
            path, kind = "/-/static/app.css", "stylesheet"
            match = re.search(rb"/-/static/app\.css\?([0-9a-f]+)", read(paths[0] + suffix)[2])
            assert match
            query = match[1].decode()
        status, media, body = read(path + ("?" + query if query else ""))
        assert status == 200 and body
        extra = (path, query)
        pins.append(
            dict(
                path=path,
                kind=kind,
                sha256=hashlib.sha256(body).hexdigest(),
                query_sha256=hashlib.sha256(query.encode()).hexdigest() if query else None,
            )
        )

    def limited(env, start):
        route = env["PATH_INFO"]
        asset = (
            route.startswith(prefix)
            and ".." not in route
            and re.fullmatch(r"/[a-zA-Z0-9_/.-]+\.(js|css|svg|png|woff2?)", route)
        )
        if env["REQUEST_METHOD"] == "GET" and (
            (route in paths and env["QUERY_STRING"] == parameter)
            or (not env["QUERY_STRING"] and asset)
            or (route, env["QUERY_STRING"]) == extra
        ):
            status, media, body = read(
                route + ("?" + env["QUERY_STRING"] if env["QUERY_STRING"] else "")
            )
            if status == 200:
                start("200 OK", [("Content-Type", media)])
                return [body]
        start("403 Forbidden", [])
        return []

    with make_server(
        "127.0.0.1", port, limited, server_class=Server, handler_class=Quiet
    ) as server:
        print(
            json.dumps(
                dict(
                    name=name,
                    port=server.server_port,
                    reference=reference,
                    pins=pins,
                    setup_seconds=round(time.monotonic() - started, 2),
                )
            ),
            flush=True,
        )
        server.serve_forever()


if __name__ == "__main__" and __debug__:
    main(sys.argv[1], Path(sys.argv[2]).resolve(), int(sys.argv[4]))
