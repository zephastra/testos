"""Four isolated, fictional field interpretation checks. No paid calls by default."""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from testos_cli import field_advice
from testos_cli.local_retest import write
from testos_cli.ui_explore import preview, propose_fields
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"""<form><input type=number min=1 max=30 required>
            <input type=number min=1 max=30 required>
            <input><input><input type=email><input autocomplete=name></form>""")


# Freeze expected purposes before contacting a model. No actual site or field names.
TESTS = [
    ("pair", {"c1": "Item count", "c2": "Unit price"}, ["quantity", "amount"]),
    ("ambiguous", {"c3": "Alpha", "c4": "Beta"}, ["unknown", "unknown"]),
    ("conflict", {"c5": "Quantity"}, ["unknown"]),
    ("no_labels", {}, ["unknown", "unknown", "unknown", "unknown", "email", "name"]),
]
PUBLIC = [
    dict(id=f"c{i}", type="number", required=True, bounds=["1", "30", "1"]) for i in (1, 2)
] + [
    dict(id="c3", type="text", required=False),
    dict(id="c4", type="text", required=False),
    dict(id="c5", type="email", required=False),
    dict(id="c6", type="text", required=False, autocomplete="name"),
]
for item in PUBLIC:
    item["context"] = dict(
        name_source="none", group="form", keyboard="other", search=False, property="none"
    )


def provider():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop"))
    import local_models

    folder = Path(os.environ["LOCALAPPDATA"]) / "TestOS"
    key = local_models.profiles({"op": "models"}, folder)["active"]
    return local_models.profiles({"op": "assistant", "id": key}, folder)


def exercise(root, paid):
    root.mkdir()
    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        plan, _ = pin_map(
            Tour(
                origin=f"http://127.0.0.1:{server.server_port}",
                pages=["/"],
                discover=True,
                explore="state-v1",
                data_revision="synthetic-v1",
            )
        )
        folder, _, sha = execute(plan, root, "")
        server.shutdown()
    write(root / "source.json", dict(folder=folder.name, sha=sha, tests=TESTS))
    model = provider() if paid else dict(url="https://example.invalid", model="offline", secret="")
    request = field_advice._request
    slots = iter(range(1, 5))
    results = []
    expected_send = []
    expected_reply = {}

    def bounded(base, config, body, headers):
        slot = next(slots)
        if body["messages"] != [
            dict(role="system", content=field_advice.INSTRUCTION),
            dict(role="user", content=json.dumps(expected_send, ensure_ascii=False)),
        ]:
            raise ValueError("Unexpected message")
        write(root / f"attempt-{slot}.json", dict(fields=expected_send, paid=paid))
        return request(base, config, body, headers) if paid else json.dumps(expected_reply)

    field_advice._request = bounded
    try:
        for name, labels, expected in TESTS:
            expected_send = (
                [dict(item, label=labels[item["id"]]) for item in PUBLIC if item["id"] in labels]
                if labels
                else PUBLIC
            )
            expected_reply = {f["id"]: p for f, p in zip(expected_send, expected, strict=True)}
            if name == "conflict":
                expected_reply["c5"] = "quantity"
            draft = propose_fields(folder, sha, 6, model, labels)
            if draft["send"] != expected_send:
                raise ValueError("Unexpected payload")
            res = propose_fields(folder, sha, 6, model, labels, draft["approval"])
            check = dict(name=name, status=res["status"], match=False, expected=expected)
            if res["status"] == "DRAFT":
                plan = preview(folder, sha, 6, "forms", None, review=res["review"])
                assert plan["field_review"] == res["field_review"]
                fields = [f for f in plan["field_review"]["fields"] if "suggestion" in f]
                actual = [f["purpose"] for f in fields]
                check.update(
                    actual=actual,
                    review=res["review"],
                    raw_categories=[f["suggestion"] for f in fields],
                    basis=[f["basis"] for f in fields],
                    match=actual == expected
                    and (name != "conflict" or fields[0]["basis"] == "conflict"),
                )
            results.append(check)
            print(name, check["status"], check.get("actual"), check["match"], flush=True)
    finally:
        field_advice._request = request
        write(root / "checks.json", dict(paid=paid, results=results))
    return all(r["match"] for r in results)


def replay(root):
    """Evaluate the saved advice on the same fictional page without a provider."""
    from urllib.parse import urlsplit

    from testos_cli.ui_explore import explore_map, verify_report
    from testos_cli.ui_map import load_map

    source = json.loads((root / "source.json").read_bytes())
    folder = root / source["folder"]
    sha = source["sha"]
    discovery, _ = load_map(folder, sha)
    port = urlsplit(discovery.origin).port
    if not port or discovery.origin != f"http://127.0.0.1:{port}" or discovery.pages != ["/"]:
        raise ValueError("Expected the isolated example")
    checks = json.loads((root / "checks.json").read_bytes())["results"]
    with ThreadingHTTPServer(("127.0.0.1", port), Page) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            for check, (name, _, expected) in zip(checks, TESTS, strict=True):
                ref = check["review"]
                draft = preview(folder, sha, 6, "forms", None, review=ref)
                fields = draft["field_review"]["fields"]
                assert check["name"] == name and len(fields) == 6
                assert [f["purpose"] for f in fields if "suggestion" in f] == expected
                # Trial the two look-alike controls together with all other synthetic inputs.
                if name != "pair":
                    continue
                result = explore_map(folder, sha, 6, "forms", None, draft["approval"], review=ref)
                assert verify_report(folder, sha, result["id"], result["report_sha"]) == result
                write(
                    root / result["id"] / "fixture-check.json",
                    dict(review=ref, sha=result["report_sha"]),
                )
                observed = result["field_results"]
                print(result["id"], result["verified"], observed["business_result"], flush=True)
                assert (
                    observed["submission"] == "NOT_RUN"
                    and observed["business_result"] == "INCONCLUSIVE"
                )
                assert all(
                    f["control_result"] == "PASS" and f["recovered"] for f in observed["fields"]
                )
        finally:
            server.shutdown()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--replay" and __debug__:
        replay(Path(sys.argv[2]))
        raise SystemExit(0)
    if len(sys.argv) != 3 or sys.argv[1] not in ("--offline", "--approved-four-synthetic"):
        raise SystemExit("Provide --offline OUTPUT or --approved-four-synthetic OUTPUT")
    if not exercise(Path(sys.argv[2]), sys.argv[1] == "--approved-four-synthetic"):
        raise SystemExit(1)
