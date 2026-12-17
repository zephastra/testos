"""Session-only HTTP transport for one explicitly paired web origin."""

import hmac
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import typer

from .ui_client import dispatch, history


def server(
    origin: str, key: str, root: Path, port: int = 17878, *, project: Path | None = None
) -> ThreadingHTTPServer:
    u = urlsplit(origin)
    if (
        not u.hostname
        or u.path
        or u.username is not None
        or u.query
        or u.fragment
        or any(ord(c) <= 32 for c in origin)
        or not (
            u.scheme == "https" or u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")
        )
    ):
        raise ValueError("Use an exact trusted Web origin without path")
    gate = Lock()
    # Never expose local runs created outside this pairing.
    paired_runs: dict[str, str] = {}
    paired_lock = Lock()
    previews: dict[str, str] = {}
    running: set[str] = set()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 20

        def handle_one_request(self) -> None:
            # Browsers may reset an idle keep-alive while we await the next request line.
            self.raw_requestline = b""
            try:
                super().handle_one_request()
            except ConnectionResetError:
                if self.raw_requestline:
                    raise
                self.close_connection = True

        def log_message(self, format: str, *args: object) -> None:
            pass

        def check(self) -> bool:
            if (
                self.path != "/tour"
                or self.headers.get("Origin") != origin
                or self.headers.get("Host") != f"127.0.0.1:{service.server_port}"
            ):
                self.reply({}, 403)
                return False
            return True

        def reply(self, value: object, status: int = 200) -> None:
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            if self.check():
                self.reply({})

        def do_POST(self) -> None:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if (
                    not 0 < size <= 32768
                    or self.headers.get("Transfer-Encoding")
                    or len(self.headers.get_all("Content-Length", [])) != 1
                ):
                    raise ValueError
                raw = self.rfile.read(size)
            except ValueError:
                self.send_error(400)
                return
            if not self.check():
                return
            if not hmac.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + key).encode()
            ):
                self.reply({}, 403)
                return
            locked = False
            active: str | None = None
            try:
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError
                if data["action"] in ("discover", "run", "retest", "driver_check", "flow_plan"):
                    locked = gate.acquire(False)
                    if not locked:
                        self.reply({}, 409)
                        return
                action = data["action"]
                if action.startswith("job_"):
                    from .flow_worker import control

                    if os.getenv("TESTOS_FLOW_BACKGROUND") != "1":
                        self.reply({}, 403)
                        return
                    self.reply(control(root, data))
                    return
                if action.startswith("engine_"):
                    from .engine_store import packages

                    manage = os.getenv("TESTOS_ENGINE_MANAGE") == "1"
                    if action != "engine_list" and not manage:
                        self.reply({}, 403)
                        return
                    result = packages(root.parent / "engines" / "k6", data)
                    self.reply({**result, "readonly": not manage, "executable": None})
                    return
                if action == "history":
                    with paired_lock:
                        allowed = paired_runs.copy()
                    self.reply(history(root, data, allowed))
                    return
                if action == "browser_info":
                    from .studio import browser_info

                    self.reply(browser_info())
                    return
                if action == "driver_check":
                    from .studio import check_browser

                    self.reply(check_browser())
                    return
                if action == "agent_status":
                    if project is None:
                        self.reply({"status": "NO_PROJECT"})
                    else:
                        from .studio import agents

                        self.reply(agents(project, {"action": "agent_status"}))
                    return
                if action not in ("preview", "flow_plan", "flow_provider"):
                    ticket = str(data["ticket"])
                    with paired_lock:
                        allowed_ticket = ticket in paired_runs
                        if action in ("run", "discover"):
                            allowed_ticket = (
                                ticket in previews and previews[ticket] == data.get("approved")
                            )
                            if allowed_ticket:
                                del previews[ticket]
                                running.add(ticket)
                                active = ticket
                        elif action == "progress":
                            allowed_ticket = allowed_ticket or ticket in running
                        elif action in ("archive", "retest"):
                            allowed_ticket = allowed_ticket and paired_runs[ticket] == data["sha"]
                    if not allowed_ticket:
                        self.reply({}, 403)
                        return
                if action in ("provider", "vision", "flow_plan", "flow_provider"):
                    from .ui_vision import environment_model, vision

                    self.reply(vision(root, data, environment_model()))
                else:
                    result = dispatch(root, data)
                    if action == "preview":
                        with paired_lock:
                            if len(previews) >= 128:
                                del previews[next(iter(previews))]
                            previews[result["ticket"]] = result["digest"]
                    if data["action"] in ("discover", "run", "retest") and "report" in result:
                        with paired_lock:
                            paired_runs[result["report"]["run_id"]] = result["sha"]
                    self.reply(result)
            except Exception:
                self.reply({}, 422)
            finally:
                if active is not None:
                    with paired_lock:
                        running.discard(active)
                if locked:
                    gate.release()

    service = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return service


def connect(
    origin: str = typer.Option("http://localhost:3001", "--origin"),
    project: Path | None = typer.Option(None, "--project", help="Expose read-only hook status"),
) -> None:
    """Connect a trusted Web origin to this local browser. Stop with Ctrl+C."""
    key = secrets.token_urlsafe(24)
    with server(origin, key, Path.home() / ".testos" / "ui-runs", project=project) as service:
        typer.echo(f"{origin} · UI pairing code: {key}")
        service.serve_forever()
