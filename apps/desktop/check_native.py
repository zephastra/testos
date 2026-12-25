"""Smoke-test the packaged local runner and the native team window on loopback."""

import os
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import desk_samples

opened = Event()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/session-ready":
            opened.set()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"""<html><body><script>
        const profile=JSON.parse(sessionStorage.getItem('testos.session'));
        if(location.pathname==='/console' && profile?.display_name==='Trial')
            fetch('/session-ready')
        </script></body></html>""")


with (
    tempfile.TemporaryDirectory() as temp,
    ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
):
    desk_samples.create(Path(temp))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        subprocess.run(
            [Path(sys.argv[1]).resolve() / "TestOS.exe", "--smoke"],
            env={
                **os.environ,
                "TESTOS_SMOKE_FIXTURES": temp,
                "WEBVIEW2_USER_DATA_FOLDER": str(Path(temp) / "webview"),
                "TESTOS_SMOKE_PORT": str(server.server_port),
            },
            timeout=110,
            check=True,
        )
        assert opened.is_set(), "Workspace did not receive the synthetic session"
    finally:
        server.shutdown()
print("Native desktop and team window OK")
