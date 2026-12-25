"""Held-out CPython documentation pages. Serve only a fixed in-memory allowlist."""

import pydoc
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import monotonic

from compare import inventory, run
from testos_cli.local_retest import write
from testos_cli.project_scan import fingerprint
from testos_cli.ui_agent import Session, preview
from testos_cli.ui_explore import coverage_report, verify_report
from testos_cli.ui_tour import pin_map
from testos_gui.tour import Tour

# Start on a module and follow both public documentation links in its header.
# No module index, which would enumerate the host's installed packages.
PAGES = ["/math.html", "/topics.html", "/keywords.html"]
CSS = "/pydoc_data/_pydoc.css"


def main(root):
    start = monotonic()
    root.mkdir()
    # Render only public built-ins once. Never send HTTP input to the Python import system.
    pages = {path: pydoc._url_handler(path, "text/html") for path in PAGES}
    assert all("Pydoc:" in html and "Pydoc: Error" not in html for html in pages.values())
    pages[CSS] = (Path(pydoc.__file__).parent / CSS[1:]).read_text(encoding="utf8")
    requests = []

    class Fixed(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            requests.append(self.path)
            if self.path not in pages:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "text/css" if self.path == CSS else "text/html")
            self.end_headers()
            self.wfile.write(pages[self.path].encode())

        def do_POST(self):
            requests.append("POST")
            self.send_error(405)

    with ThreadingHTTPServer(("127.0.0.1", 0), Fixed) as http:
        Thread(target=http.serve_forever, daemon=True).start()
        try:
            origin = f"http://127.0.0.1:{http.server_port}"
            assets, reference = inventory(origin, PAGES)
            assert assets == [CSS] and not any(r["blocked"] for r in reference.values())
            plan, _ = pin_map(
                Tour(
                    origin=origin,
                    pages=PAGES,
                    assets=assets,
                    depth=1,
                    max_pages=len(PAGES),
                    discover=True,
                    explore="state-v1",
                )
            )
            write(
                root / "reference.json",
                dict(
                    interpreter=sys.version.split()[0],
                    inventory=reference,
                    content=fingerprint(pages),
                    seconds=round(monotonic() - start, 2),
                ),
            )
            counts = []
            for i in range(2):
                record, _ = run(plan, root, str(i))
                write(root / f"map-{i}.json", record)
                assert set(record["visited"]) == set(PAGES)
                assert record["observed"] == sum(x["controls"] for x in reference.values())
                source, sha = root / record["id"], record["sha"]
                refs = []
                for goal in ("forms", "navigation"):
                    args = (source, sha, goal, 6, "anonymous")
                    review = preview(*args)
                    if not review["actions"]:
                        continue
                    session = Session(*args, review["approval"])
                    msg = session.call()
                    while msg["status"] == "READY":
                        msg = session.call(dict(turn=msg["turn"], action=msg["available"][0]["id"]))
                    assert msg["status"] == "FINISHED" and session.call() == msg
                    report = verify_report(source, sha, msg["run"], msg["report_sha"])
                    assert report["submission"] == "NOT_RUN"
                    assert report["business_result"] == "INCONCLUSIVE"
                    assert all(r["recovered"] for r in report["history"])
                    refs.append(report["id"] + ":" + report["report_sha"])
                coverage = coverage_report(source, sha, refs, review_gaps=True)
                write(root / f"coverage-{i}.json", coverage)
                assert set(requests) <= set(pages) and coverage["discovered"] == record["observed"]
                counts.append([coverage[k] for k in ("verified", "failed", "discovered")])
                print(counts[-1], flush=True)
            assert counts[0] == counts[1]
        finally:
            http.shutdown()


if __name__ == "__main__" and __debug__:
    main(Path(sys.argv[1]).resolve())
