"""Login adapter for synthetic upstream instances. Never mounts an existing database."""

import json
import secrets
import sys
from pathlib import Path

from werkzeug.serving import make_server
from werkzeug.test import Client
from werkzeug.wrappers import Request, Response


def host(name, role, directory, assets, mode, port):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from host import REFERENCES, STATIC, Quiet, application

    if name not in ("trac", "sqlite") or role not in ("reader", "analyst"):
        raise ValueError("Unknown fixture")
    directory.mkdir()
    app = application(name, directory, None, True)
    origins = {
        "sqlite": REFERENCES["sqlite"],
        "trac": ["/report", "/timeline", "/search", "/roadmap", "/about", "/query"],
    }
    pages = origins[name][: 3 if role == "reader" else 6]
    if name == "sqlite":
        one_time = secrets.token_urlsafe(32)
        from sqlite_web import sqlite_web as web

        web.app.secret_key = secrets.token_bytes(32)
        web.install_auth_handler(one_time)
        assert Client(app, Response).get("/").status_code == 302
    else:
        assert b"trac-logout" not in Client(app, Response).get("/report").data
    static = set(json.loads(assets.read_bytes())["assets"])
    if name == "trac":
        static.add("/chrome/common/extlink.gif")
    assert all(p.startswith(STATIC[name]) and ".." not in p for p in static)
    stats = dict(logins=0, documents=0, refused=0, unexpected=0, assets=0)

    def log():
        (directory / "counts.json").write_text(json.dumps(stats, indent=2))

    def login():
        c = Client(app, Response)
        if name == "sqlite":
            result = c.post("/login/", data={"password": one_time})
            assert result.status_code == 302 and c.get_cookie(app.config["SESSION_COOKIE_NAME"])
            assert c.get("/").status_code == 200
        else:
            result = c.get("/login", environ_overrides={"REMOTE_USER": role})
            assert result.status_code in (302, 303) and c.get_cookie("trac_auth")
            assert b"trac-logout" in c.get("/report").data
        return c

    log()
    client = None
    handle = None
    seen = 0

    @Request.application
    def adapter(req):
        nonlocal client, handle, seen
        if req.method == "GET" and not req.query_string:
            if req.path == "/__testos__/session":
                client = login()
                handle = secrets.token_urlsafe(32)
                seen = 0
                stats["logins"] += 1
                log()
                reply = Response(status=204, headers={"X-TestOS-Role": role})
                reply.set_cookie("scope", handle, httponly=True, samesite="Strict")
                return reply
            if not handle or req.cookies.get("scope") != handle:
                stats["refused"] += 1
                log()
                return Response(status=401)
            if req.path in pages or req.path in static:
                if req.path in pages:
                    if mode == "expiry" and seen == 1:
                        handle = None
                        stats["refused"] += 1
                        log()
                        return Response(status=401)
                    seen += 1
                    stats["documents"] += 1
                else:
                    stats["assets"] += 1
                log()
                result = client.get(req.path)
                if name == "trac" and req.path in pages and b"trac-logout" not in result.data:
                    return Response(status=403)
                return Response(
                    result.data,
                    status=result.status_code,
                    content_type=result.content_type,
                    headers={"X-TestOS-Role": role},
                )
        stats["unexpected"] += 1
        log()
        return Response(status=403)

    with make_server("127.0.0.1", port, adapter, request_handler=Quiet) as server:
        print(
            json.dumps(dict(port=server.server_port, pages=pages, assets=sorted(static))),
            flush=True,
        )
        server.serve_forever()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    host(
        sys.argv[1],
        sys.argv[2],
        Path(sys.argv[3]),
        Path(sys.argv[4]),
        sys.argv[5],
        int(sys.argv[6]),
    )
