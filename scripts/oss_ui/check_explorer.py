"""Offline by default. Explicit opt-in for at most six synthetic model choices."""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from testos_cli import explorer_choice
from testos_cli.ui_explore import explore_map, preview, verify_report
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour

HTML = b"""<!doctype html><title>Mock</title>
<form><input><input type=checkbox required><select><option>A</option>
<option>B</option></select></form>
<button type=button aria-describedby=tip onmouseenter="tip.hidden=false"
 onmouseleave="tip.hidden=true">Info</button>
<span id=tip role=tooltip hidden>Example</span>
<textarea rows=2>1\n2\n3\n4\n5\n6\n7\n8\n9\n10</textarea>
<input type=file accept=".txt"><button type=submit>Submit</button>"""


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


def provider(root):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop"))
    import local_models

    folder = Path(os.environ["LOCALAPPDATA"]) / "TestOS"
    key = local_models.profiles({"op": "models"}, folder)["active"]
    model = local_models.profiles({"op": "assistant", "id": key}, folder)
    send = explorer_choice._request
    slots = iter(range(1, 7))

    def counted(base, config, body, headers):
        slot = next(slots)
        assert body["messages"][0]["content"] == explorer_choice.INSTRUCTION
        public = json.loads(body["messages"][1]["content"])
        assert set(public) == {"goal", "available", "checked"}
        assert public["goal"] in explorer_choice.OBJECTIVES.values()
        assert all(set(a) == {"id", "type", "required"} for a in public["available"])
        assert all(set(a) == {"id", "type", "required", "state"} for a in public["checked"])
        with (root / f"attempt-{slot}.json").open("x") as f:
            json.dump(public, f)
        return send(base, config, body, headers)

    explorer_choice._request = counted
    return model


def main():
    if sys.argv[1:] == ["--approved-six-synthetic"]:
        root = Path("work/w70/model")
        root.mkdir()
        model = provider(root)
    elif len(sys.argv) == 3 and sys.argv[1] == "--offline":
        root = Path(sys.argv[2])
        root.mkdir()
        model = None
    else:
        raise SystemExit("Select an offline folder or authorize the six synthetic calls")
    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        tour, _ = pin_map(
            Tour(
                origin=f"http://127.0.0.1:{server.server_port}",
                pages=["/"],
                explore="state-v1",
                discover=True,
                data_revision="synthetic-v1",
            )
        )
        folder, _, sha = execute(tour, root, "")
        for goal, count in [("forms", 3), ("navigation", 2), ("attachments", 1)]:
            draft = preview(folder, sha, count, goal, model)
            assert len(draft["actions"]) == count
            result = explore_map(folder, sha, count, goal, model, draft["approval"])
            with (root / (goal + ".json")).open("x") as output:
                json.dump(
                    dict(
                        folder=folder.name,
                        sha=sha,
                        id=result["id"],
                        report_sha=result["report_sha"],
                    ),
                    output,
                )
            assert verify_report(folder, sha, result["id"], result["report_sha"]) == result
            print(
                goal,
                result["reason"],
                [(a["kind"], a["result"]) for a in result["history"]],
                flush=True,
            )
        server.shutdown()


if __name__ == "__main__" and __debug__:
    main()
