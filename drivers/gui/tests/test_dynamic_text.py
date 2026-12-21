"""Only approved time / identifier changes can affect fresh-context recovery."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import pytest
from testos_cli.ui_tour import execute, signature
from testos_gui.tour import Tour

ORIGIN = "http://127.0.0.1:5555"
RULE = dict(path="/", tag="time", ordinal=0, kind="clock")


def test_explicit_scope_preserves_old_approvals() -> None:
    empty = Tour(origin=ORIGIN, pages=["/"])
    assert "dynamic_text" not in empty.model_dump()
    assert signature(empty, False) != signature(
        Tour.model_validate(dict(empty.model_dump(), dynamic_text=[RULE])), False
    )
    for invalid in [
        [RULE, RULE],
        [{**RULE, "tag": "input"}],
        [{**RULE, "path": "/x"}],
        [{**RULE, "kind": "number"}],
    ]:
        with pytest.raises(ValueError):
            Tour.model_validate(dict(empty.model_dump(), dynamic_text=invalid))


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="real Chromium")
@pytest.mark.parametrize(
    "kind,tag,tokens",
    [
        ("clock", "time", ["10:10:10", "10:10:11"]),
        ("duration", "footer", ["1.234ms", "0.45ms"]),
        (
            "uuid",
            "small",
            ["00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"],
        ),
    ],
)
def test_fresh_and_drift(tmp_path: Path, kind: str, tag: str, tokens: list[str]) -> None:
    mode = "normal"
    visits: list[str] = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            i = len(visits) % 2
            visits.append(self.path)
            balance = 10 + i if mode == "drift" else 10
            token = "other" if mode == "missing" else tokens[i]
            extra = f"<span>{token}</span>" if mode == "ambiguous" else ""
            value = str(i) if mode == "field" else ""
            body = (
                f"<!doctype html><html lang=en><title>Demo</title><main><h1>Balance {balance}</h1>"
                f"<label>Search<input value='{value}'></label></main>"
                f"<{tag}>{token}</{tag}>{extra}</html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as srv:
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            base = dict(
                origin=f"http://127.0.0.1:{srv.server_port}",
                pages=["/"],
                pixels=True,
                data_revision="demo",
            )

            def run(**options: Any) -> dict[str, Any]:
                visits.clear()
                plan = Tour.model_validate(dict(**base, **options))
                node: dict[str, Any] = execute(plan, tmp_path, "")[1]["runs"][0]["nodes"][0]
                return node

            state = run(discover=True)["state"]
            assert not any(t in json.dumps(state) for t in tokens)
            assert state["dynamic_candidates"] == [dict(RULE, kind=kind, tag=tag)]
            actions = [json.loads(state["candidates"][0])]
            if kind == "clock":
                assert "restore_failed" in run(toggles=actions)["gaps"]
            args = dict(toggles=actions, dynamic_text=state["dynamic_candidates"])
            ok = run(**args)
            assert not ok["gaps"] and ok["state"]["fresh_state"]
            assert ok["state"]["checks"][0]["result"] == "PASS"
            assert ok["state"]["dynamic_pixels"] == 0
            if kind == "clock":
                mode = "ambiguous"
                assert "dynamic_text_unmatched" in run(**args)["gaps"]
                mode = "field"
                assert "restore_failed" in run(**args)["gaps"]
            mode = "drift"
            bad = run(**args)
            assert "restore_failed" in bad["gaps"] and not bad["state"]["fresh_state"]
            mode = "missing"
            assert "dynamic_text_unmatched" in run(**args)["gaps"]
        finally:
            srv.shutdown()
            thread.join()


def test_changes_must_be_local(tmp_path: Path) -> None:
    import io

    from PIL import Image
    from testos_cli.ui_report import compare, fingerprint
    from testos_gui.dynamic import approved_pixel_changes

    def picture(*dots: tuple[int, int]) -> bytes:
        buf = io.BytesIO()
        image = Image.new("RGB", (30, 20))
        for dot in dots:
            image.putpixel(dot, (255, 255, 255))
        image.save(buf, "PNG")
        return buf.getvalue()

    boxes = [dict(box=[1, 1, 10, 10])]
    assert approved_pixel_changes(picture(), picture((3, 4)), boxes) == 1
    assert approved_pixel_changes(picture(), picture((3, 4), (10, 10)), boxes) == -1

    # A baseline must still show changes both inside and outside the approved region.
    old = picture()
    (tmp_path / "case.png").write_bytes(old)
    node: dict[str, Any] = dict(key="case", gaps=[], state={"dynamic_text": boxes})
    run: dict[str, Any] = dict(profile="test", nodes=[node], viewport=[30, 20])
    baseline = dict(run, nodes=[dict(node, sha256=fingerprint(old))])
    images = {"case": picture((3, 4), (12, 12))}
    compare([run], dict(runs=[baseline]), tmp_path, images)
    assert not node["gaps"] and node["visual"]["pixels"] == 2
    assert node["visual"]["regions"] == [1] and images["case-before"] == old
    assert "case-diff" in images
