"""Full local CLI replay with a disposable 100-link application and two injected faults."""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from testos_cli.main import app
from testos_cli.ui_map import load_map, summary
from typer.testing import CliRunner

pages = {"/" + str(i): f"<p>Page {i}</p>" for i in range(100)}
pages["/"] = " ".join(f'<a href="{p}">Page {p[1:]}</a>' for p in pages)
pages["/"] += ' <a href="/0">Return</a> <a href="/skip?x">Not in scope</a>'
pages["/4"] += "<input type=number required min=-2 max=6>"
pages["/7"] += "<input minlength=3 maxlength=5 required>"
pages["/43"] += "<input type=range min=1 max=8 value=4>"
pages["/90"] += """<div role=tablist>
<button role=tab aria-selected=true>One</button>
<button role=tab aria-selected=false>Two</button></div>
<script>for(const el of document.querySelectorAll('button'))el.onclick=()=>{
for(const t of document.querySelectorAll('button'))t.setAttribute('aria-selected',el===t)
}</script>"""
hits: list[str] = []


class Site(BaseHTTPRequestHandler):
    broken = True

    def do_GET(self):
        hits.append(self.path)
        if self.path not in pages:
            self.send_error(404)
            return
        html = pages[self.path]
        if self.broken:
            html = html.split("<script>")[0].replace(
                "type=range", 'type=range oninput="this.value=4"'
            )
        content = "<!doctype html><html lang=en><title>UI</title><main>" + html + "</main></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(content.encode())

    def log_message(self, fmt, *args):
        pass


def main(root: Path, origin: str) -> None:
    cli = CliRunner()
    rows = []
    root.mkdir()
    evidence = root / "artifacts"

    def run(args: list[str], expected=0, replay=None):
        before = len(hits)
        spec = ["ui-tour", "--evidence-dir", str(evidence), *args]
        preview = cli.invoke(app, spec)
        assert preview.exit_code == 0 and len(hits) == before, preview.output
        digest = preview.output.split("--approve ")[-1].strip()
        assert re.fullmatch("[0-9a-f]{64}", digest)
        spec.extend(["--approve", digest])
        if replay:
            spec.extend(["--replay", str(replay[0]), "--replay-sha", replay[1]])
        result = cli.invoke(app, spec)
        assert result.exit_code == expected, (result.output, result.exception)
        sha = result.output.split("SHA256 ")[1].splitlines()[0].strip()
        folder = next(p for p in evidence.glob("tour-*") if p.name in result.output)
        plan, data = load_map(folder, sha)
        assert data["plan_hash"] == digest and not set(hits) - pages.keys()
        assert data["coverage"]["loaded"] == len(plan.pages)
        row = dict(
            **summary(data),
            run=folder.name,
            sha=sha,
            plan=digest,
            retest=data.get("retest"),
            original=data.get("original"),
        )
        rows.append(row)
        print(json.dumps(row), flush=True)
        (root / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
        return folder, sha

    def draft(previous, mode, count):
        path = root / (mode + ".json")
        before = len(hits)
        result = cli.invoke(
            app,
            [
                "ui-map",
                str(previous[0]),
                "--sha",
                previous[1],
                "--draft",
                str(path),
                "--mode",
                mode,
            ],
        )
        assert result.exit_code == 0 and len(hits) == before, result.output
        detail = json.loads(result.output)["draft"]
        assert detail["execution"] == "NOT_RUN"
        assert detail["new_paths" if mode == "pages" else "checks"] == count
        return ["--plan", str(path)]

    initial = run(["--explore", origin + "/"])
    assert hits == ["/"]
    expanded = run(draft(initial, "pages", 100))
    assert len(set(hits)) == 101 and rows[-1]["coverage"]["verified"] == 0
    plan = draft(expanded, "checks", 4)
    bad = run(plan, expected=1)
    assert rows[-1]["coverage"]["failed"] == 2
    Site.broken = False
    run(plan, replay=bad)
    assert rows[-1]["retest"] == "NOT_REPRODUCED_IN_SCOPE"
    assert rows[-1]["plan"] == rows[-2]["plan"]
    assert rows[-1]["coverage"]["verified"] == 4 and rows[-1]["coverage"]["failed"] == 0
    assert load_map(*bad)[1]["coverage"]["failed"] == 2


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            main(Path(sys.argv[1]).resolve(), f"http://127.0.0.1:{server.server_port}")
        finally:
            server.shutdown()
