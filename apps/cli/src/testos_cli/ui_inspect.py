"""Local, observation-only UI checks. Never an application release verdict."""

import asyncio
import json
from html import escape
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer
from testos_evidence import FileSystemEvidenceStore
from testos_gui.inspection import SAMPLE, local_origin
from testos_gui.web import WebPlaywrightDriver

LABELS = {
    "page_error": "未处理的脚本异常",
    "console_error": "控制台错误",
    "http_error": "HTTP 错误响应",
    "transport_error": "网络传输失败",
    "overflow_px": "页面横向溢出（像素）",
    "broken_images": "疑似损坏图片",
    "covered_centers": "控件中心被其他元素命中",
}


def render(data: dict[str, Any]) -> str:
    metrics = data["metrics"]
    rows = ""
    for name, label in LABELS.items():
        value = (
            metrics.get(name, "未采集")
            if name in ("overflow_px", "broken_images", "covered_centers")
            else data["counts"].get(name, 0)
        )
        color = "#ffbf87" if value else "#78e0c1"
        rows += f'<tr><td>{label}</td><td style="color:{color}">{value}</td></tr>'
    state = {
        "REVIEW": "发现需复核的现象",
        "INCOMPLETE": "采集不完整",
        "OBSERVED": "本次采样未发现上述异常",
    }[data["status"]]
    codes = [str(e["status"]) for e in data["events"] if e["status"]]
    reasons = {
        "blocked_origin": "已阻止跨来源请求",
        "blocked_method": "已阻止非 GET 请求",
        "blocked_redirect": "已阻止重定向",
        "blocked_navigation": "已阻止额外导航",
        "blocked_socket": "已阻止 WebSocket",
        "over_budget": "请求数超过上限",
        "pending_requests": "存在未完成请求",
        "event_limit": "事件明细已截断",
        "element_limit": "仅抽样前 500 个控件或图片",
        "navigation_or_snapshot": "导航或快照未完整采集",
    }
    gaps = escape("、".join(reasons.get(k, k) for k in data["gaps"]) or "无已知采集缺口")
    scope = "内置故障样例" if data["scope"] == "sample" else "本机页面"
    return f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TestOS · UI 巡检</title><style>
body{{background:#091322;color:#edf4ff;font:16px/1.7 system-ui;margin:6vh auto;
max-width:760px;padding:0 20px}}small{{color:#78e0c1;letter-spacing:2px}}
table{{background:#122239;width:100%;border-radius:16px;padding:12px}}
td{{padding:9px 12px;border-bottom:1px solid #22344e}}td+td{{text-align:right}}
p{{color:#bdd0e8;overflow-wrap:anywhere}}</style>
<small>TESTOS / UI · {scope}</small><h1>{state}</h1>
<p>发现 {metrics.get("controls", "未知")} 个控件 · 中心位于视口内
{metrics.get("in_view", "未知")} 个 · 请求 {data["requests"]} 次</p>
<table>{rows}</table><p>错误或重定向状态码　{"、".join(codes) or "无记录"}</p>
<p>采集范围　{gaps}</p><p>仅观察一个页面，未点击控件、未验证业务流程。
控制台与网络事件可能来自同一问题。此报告不能作为发布通过依据。</p></html>"""


def ui_inspect(
    url: str = typer.Argument(""),
    sample: bool = typer.Option(False, "--sample"),
    allow_local_execution: bool = typer.Option(False, "--allow-local-execution"),
    evidence_dir: Path = typer.Option(Path("artifacts"), "--evidence-dir"),
) -> None:
    """Observe a trusted HTTP loopback page or offline --sample. Never clicks controls."""
    if sample == bool(url):
        raise typer.BadParameter("Choose --sample or one local URL")
    if not sample and not allow_local_execution:
        raise typer.BadParameter("Trusted local sites require --allow-local-execution")
    target = SAMPLE if sample else url
    try:
        local_origin(target)
    except ValueError as exc:
        raise typer.BadParameter("Expected http://127.0.0.1[:port]/path only") from exc
    try:
        data = asyncio.run(WebPlaywrightDriver().inspect_local_page(target, sample=sample))
    except Exception as exc:
        typer.echo(
            f"Inspection unavailable ({type(exc).__name__}). Check Playwright Chromium.", err=True
        )
        raise typer.Exit(2) from exc
    review = bool(data["counts"]) or any(data["metrics"].get(k) for k in LABELS)
    data["status"] = "INCOMPLETE" if data["gaps"] else "REVIEW" if review else "OBSERVED"
    run_id = "ui-" + uuid4().hex
    data["run_id"] = run_id
    store = FileSystemEvidenceStore(evidence_dir)
    artifacts = [
        store.write_text(run_id, "inspection.json", json.dumps(data, indent=2), kind="snapshot"),
        store.write_text(run_id, "report.html", render(data), kind="report"),
    ]
    manifest = {
        "run_id": run_id,
        "status": data["status"],
        "artifacts": [a.model_dump(mode="json") for a in artifacts],
    }
    store.write_text(run_id, "manifest.json", json.dumps(manifest, indent=2), kind="report")
    typer.echo(f"{data['status']}  {(evidence_dir / run_id / 'report.html').resolve()}")
    raise typer.Exit({"INCOMPLETE": 2, "REVIEW": 1, "OBSERVED": 0}[data["status"]])
