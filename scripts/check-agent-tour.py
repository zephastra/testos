"""Host one disposable read-only page, wait for a developer fix, replay once."""
import argparse
import hashlib
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any
from uuid import uuid4

from testos_cli.ui_client import dispatch

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--preflight", action="store_true", help="Check the fixture without a client")
preflight = parser.parse_args().preflight
prefix = "ui-preflight-" if preflight else "repair-"
root = Path("work") / (prefix + uuid4().hex[:12])
root.mkdir(parents=True)
app = root / "orders.html"
requirement = root / "requirement.txt"
requirement.write_text("Filters must open and close on successive clicks.")
rule = requirement.read_bytes()
app.write_text(
    '<!doctype html><html lang="en"><title>Orders</title><h1>Orders</h1>'
    '<details data-testid="filters"><summary onclick="event.preventDefault()">'
    'Filters</summary>Open orders</details></html>'
)


def toggle_passed(result: dict[str, Any]) -> bool:
    checks = [c for c in result["checks"] if c["kind"] == "details"]
    return bool(checks) and all(
        c["result"] == "PASS" and c.get("opened") is True and c.get("closed") is True
        for c in checks
    )


page = app


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        if self.path != "/" or page.is_symlink() or not page.is_file():
            self.send_error(404)
            return
        data = page.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    request = dict(
        url=f"http://127.0.0.1:{server.server_port}/",
        pixels=True, toggles=[dict(path="/", test_id="filters")],
    )
    before = hashlib.sha256(app.read_bytes()).hexdigest()
    plan = dispatch(root, dict(action="preview", **request))
    ticket = plan["ticket"]
    out = dispatch(root, dict(action="run", approved=plan["digest"], ticket=ticket, **request))
    print(root, ticket, out["report"]["status"], out["report"]["gaps"], flush=True)
    feedback = json.loads((root / ticket / "agent.json").read_text(encoding="utf8"))
    if out["report"]["status"] != "REVIEW" or not any(
        c["result"] == "FAIL" and c.get("opened") is False for c in feedback["checks"]
    ):
        print("未观察到预期的展开失败，请保留本轮记录并检查环境。")
        raise SystemExit(2)
    if (
        feedback["report_sha256"] != out["sha"]
        or feedback["plan_hash"] != plan["digest"]
        or feedback["run_id"] != ticket
        or out["report"]["gaps"]
    ):
        raise SystemExit("初始报告不完整或计划不匹配，保留现场。")
    if preflight:
        # No repair signal, client or client evidence in this directory.
        archived = dispatch(root, dict(action="archive", ticket=ticket, sha=out["sha"]))
        pending = dispatch(root, dict(action="retest", ticket=ticket, sha=out["sha"]))
        if (
            archived != out or not pending.get("waiting")
            or (root / ticket / "retest.consumed").exists()
        ):
            raise SystemExit("原始报告回读或等待复测检查失败。")
        # Run a separate known-good control. Leave the failed page and ticket intact.
        page = root / "control.html"
        page.write_bytes(app.read_bytes().replace(b' onclick="event.preventDefault()"', b""))
        control = dispatch(root, dict(action="preview", **request))
        if control["digest"] != plan["digest"] or control["ticket"] == ticket:
            raise SystemExit("对照范围已变化，不能比较。")
        good = dispatch(root, dict(
            action="run", approved=plan["digest"], ticket=control["ticket"], **request
        ))
        agent = root / control["ticket"] / "agent.json"
        observed = json.loads(agent.read_text(encoding="utf8"))
        if (
            good["report"]["status"] != "OBSERVED" or good["report"]["gaps"]
            or observed["report_sha256"] != good["sha"] or not toggle_passed(observed)
            or dispatch(root, dict(action="archive", ticket=ticket, sha=out["sha"])) != out
        ):
            raise SystemExit("对照未完成展开与恢复，或原始报告已改变。")
        record = dict(
            scope="local_preflight", client="NOT_RUN", original=ticket,
            plan=plan["digest"], report=out["sha"], waiting=True,
            control=control["ticket"], control_report=good["sha"], control_status="OBSERVED",
        )
        (root / "preflight.json").write_text(json.dumps(record, indent=2))
        print("本地预检完成。未调用 WorkBuddy，未发送复测信号。", flush=True)
        server.shutdown()
        raise SystemExit(0)

    instructions = (
        f"请根据 requirement.txt 和 {ticket}/agent.json 修复 orders.html 的筛选器交互。"
        "保留控件标识和业务内容。只改 orders.html，不改需求、计划、报告或截图。"
        f"修复后，把 agent.json 里的 report_sha256 原值写入 {ticket}/retest.request，"
        "使用 UTF-8 无 BOM 纯文本，只发一次。无需手动测试、开启服务或修改其他文件。"
    )
    (root / "README.md").write_text(instructions, encoding="utf8")
    print("请在 WorkBuddy 中打开以下目录，保持本窗口运行，等待时间 15 分钟。")
    print(root.resolve())
    print("发送给 WorkBuddy 的指令")
    print(instructions, flush=True)
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        if not (root / ticket / "retest.request").is_file():
            time.sleep(1)
            continue
        if requirement.is_symlink() or requirement.read_bytes() != rule:
            raise SystemExit("需求已变更，保留原报告并停止复测。")
        again = dispatch(root, dict(action="retest", ticket=ticket, sha=out["sha"]))
        if not again.get("waiting"):
            break
        time.sleep(1)
    else:
        raise SystemExit("No repair signal")
    result = again["report"]
    if (
        result["original"] != ticket or result["plan_hash"] != plan["digest"]
        or dispatch(root, dict(action="archive", ticket=ticket, sha=out["sha"])) != out
    ):
        raise SystemExit("复测与原始记录不匹配。")
    summary = dict(
        before=before, after=hashlib.sha256(app.read_bytes()).hexdigest(),
        original=ticket, replay=result["run_id"], plan=plan["digest"], result=result["retest"],
    )
    (root / "comparison.json").write_text(json.dumps(summary, indent=2))
    print(summary)
    print((root / result["run_id"] / "report.html").resolve())
    server.shutdown()
    replay = json.loads((root / result["run_id"] / "agent.json").read_text(encoding="utf8"))
    if (
        before == summary["after"]
        or requirement.is_symlink()
        or requirement.read_bytes() != rule
        or result["retest"] != "NOT_REPRODUCED_IN_SCOPE"
        or replay["report_sha256"] != again["sha"]
        or not toggle_passed(replay)
    ):
        raise SystemExit("未确认修复。请保留原始失败和复测证据。")
    print("固定范围内未复现，原始报告已保留。")
