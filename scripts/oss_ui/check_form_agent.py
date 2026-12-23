"""Local A/B/C/vision comparison. Live mode requires a reviewed manifest and fresh consent."""

import base64
import hashlib
import json
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from check_fields import provider
from compare import application
from testos_cli import form_agent
from testos_cli.form_context import capture_context
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint
from testos_cli.ui_explore import explore_map, preview, scope, verify_report
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour

FAKE = dict(url="https://provider.invalid", model="mock", secret="")
HTML = b"""<!doctype html><html lang="en"><title>Sample</title>
<style>body{font:18px system-ui;margin:42px}label,input{display:block;margin:10px}
input{width:200px;height:30px}fieldset{width:300px}</style>
<h1>New item</h1><form><fieldset><legend>Item details</legend>
<label for="f1">Unit price</label><input id="f1">
<label for="f2">Quantity</label><input id="f2"></fieldset></form></html>"""
CASES = ("anonymous", "captions", "vision", "dashboard")


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(HTML)


@contextmanager
def fixture(port=0):
    with ThreadingHTTPServer(("127.0.0.1", port), Page) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server.server_port
        finally:
            server.shutdown()


def setup(root, home, external):
    root.mkdir()
    with fixture() as port:
        plan, _ = pin_map(
            Tour(origin=f"http://127.0.0.1:{port}", pages=["/"], discover=True, explore="state-v1")
        )
        folder, _, sha = execute(plan, root, "")
        pinned, draft = scope(folder, sha, 1, "forms", None)
        pre = capture_context(folder, pinned, draft, True)
        cap = capture_context(folder, pinned, draft, True, pre["approval"])
        synthetic = dict(path=str(folder), sha=sha, context=cap["context"], port=port)
    doc = read(external / "index.json")
    run = doc["runs"][0]
    dashboard = dict(
        path=str(external / run["id"]),
        sha=run["sha"],
        context=doc["context"]["context"],
        port=doc["port"],
    )
    write(root / "sources.json", dict(synthetic=synthetic, dashboard=dashboard, home=str(home)))


def case_setup(sources, case, model):
    info = sources["dashboard" if case == "dashboard" else "synthetic"]
    args = (Path(info["path"]), info["sha"], 2, "forms")
    mode = dict(
        agent_context="anonymous" if case == "anonymous" else info["context"],
        focus="name" if case == "dashboard" else "quantity",
        with_image=case == "vision",
    )
    pre = preview(*args, model, **mode)
    return args, mode, pre


def mock(case, data):
    if case == "anonymous":
        return dict(action=data["available"][0]["id"], purpose="unknown", check="unknown")
    first = not data["checked"]
    if case == "dashboard":
        return dict(
            action="c7" if first else "c1",
            purpose="name" if first else "query",
            check="readback" if first else "filter",
        )
    return dict(
        action="c2" if first else "c1", purpose="quantity" if first else "amount", check="numeric"
    )


def evaluate(root, live_sha=""):
    sources = read(root / "sources.json")
    live = bool(live_sha)
    out = root / ("live" if live else "offline")
    manifest = {}
    for case in CASES:
        args, mode, pre = case_setup(sources, case, FAKE)
        manifest[case] = dict(
            fields=pre["sharing"]["fields"],
            focus=mode["focus"],
            image=pre["agent"]["image_sha"],
            prompt=pre["decisions"]["prompt"],
            scope=pre["sha"],
            limit=2,
        )
    if live:
        if live_sha != fingerprint(manifest) or manifest != read(root / "manifest.json"):
            raise ValueError("Review changes before making any requests")
    else:
        write(root / "manifest.json", manifest)
        print("review", fingerprint(manifest), flush=True)
    out.mkdir()
    model = provider() if live else FAKE
    original = form_agent._request
    sent = 0
    results = {}
    try:
        for case in CASES:
            args, mode, pre = case_setup(sources, case, model)
            public = manifest[case]
            turns = 0

            def bounded(base, cfg, body, headers, *, case=case, public=public):
                nonlocal turns, sent
                if (
                    turns >= 2
                    or sent >= 8
                    or body["messages"][0] != dict(role="system", content=form_agent.INSTRUCTION)
                ):
                    raise ValueError("Unexpected request")
                user = body["messages"][1]["content"]
                if case == "vision":
                    raw = base64.b64decode(
                        user[1]["image_url"]["url"].split(",", 1)[1], validate=True
                    )
                    if hashlib.sha256(raw).hexdigest() != public["image"] or len(user) != 2:
                        raise ValueError("Unreviewed image")
                    user = user[0]["text"]
                data = json.loads(user)
                if (
                    set(data) != {"focus", "available", "checked"}
                    or data["focus"] != public["focus"]
                    or any(f != public["fields"][f["id"]] for f in data["available"])
                    or len(data["checked"]) != turns
                    or any(
                        set(r) != {"id", "purpose", "state", "result"}
                        or r["id"] not in public["fields"]
                        or r["purpose"] not in form_agent.PURPOSES
                        or r["state"] != "restored"
                        or r["result"] != "PASS"
                        for r in data["checked"]
                    )
                ):
                    raise ValueError("Unreviewed model input")
                sent += 1
                turns += 1
                write(out / f"attempt-{sent}.json", dict(case=case, request=fingerprint(data)))
                if live:
                    return original(base, cfg, body, headers)
                return json.dumps(mock(case, data))

            form_agent._request = bounded
            if case == "dashboard":
                host = Path(__file__).with_name("additional_host.py")
                target = application(
                    Path(sources["home"]), case, out, sources[case]["port"], True, host=host
                )
            else:
                target = fixture(sources["synthetic"]["port"])
            with target:
                if not live and case == "anonymous":
                    control = preview(*args, None, fields=True)
                    result = explore_map(*args, None, control["approval"], fields=True)
                    assert verify_report(*args[:2], result["id"], result["report_sha"]) == result
                    write(out / "control.json", result)
                result = explore_map(*args, model, pre["approval"], **mode)
            write(out / (case + ".json"), result)
            assert verify_report(*args[:2], result["id"], result["report_sha"]) == result
            observed = [(r["id"], r["trial"]["purpose"]) for r in result["history"]]
            results[case] = dict(
                turns=turns,
                observed=observed,
                verified=result["verified"],
                restored=sum(x["recovered"] for x in result["history"]),
                reason=result["reason"],
                errors=[r["error"] for r in result["agent_turns"] if "error" in r],
            )
            print(case, results[case], flush=True)
            if not live:
                assert turns == result["verified"] == 2 and not results[case]["errors"]
    finally:
        form_agent._request = original
        write(out / "index.json", dict(live=live, sent=sent, results=results))


if __name__ == "__main__" and __debug__:
    if len(sys.argv) == 5 and sys.argv[1] == "--offline":
        output = Path(sys.argv[2]).resolve()
        setup(output, Path(sys.argv[3]).resolve(), Path(sys.argv[4]).resolve())
        evaluate(output)
    elif len(sys.argv) == 4 and sys.argv[1] == "--approved-eight":
        evaluate(Path(sys.argv[2]).resolve(), sys.argv[3])
    else:
        raise SystemExit("Choose --offline OUT HOME DASHBOARD, or --approved-eight OUT REVIEW_HASH")
