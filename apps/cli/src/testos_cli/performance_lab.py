"""Local, read-only reference workload. No user-supplied URL or credentials."""

import html
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

from testos_contracts import ExecutionRequest, PerformanceScenario
from testos_driver_sdk import DriverContext
from testos_kernel import decide
from testos_kernel.performance_series import compare_series, fingerprint
from testos_kernel.validity import performance_validity

Record = dict[str, Any]


class LocalServer(ThreadingHTTPServer):
    delay: float


class Orders(BaseHTTPRequestHandler):
    server: LocalServer

    def log_message(self, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        if self.path not in ("/session", "/orders"):
            self.send_error(404)
            return
        self.send_response(200)
        if self.path == "/session":
            user = uuid4().hex
            self.send_header("Set-Cookie", f"user={user}; Path=/")
        else:
            time.sleep(self.server.delay)
            user = self.headers.get("Cookie", "").removeprefix("user=")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"status": "ready", "customerId": user}).encode())


def _save(path: Path, data: Record) -> None:
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)


def _page(result: Record) -> str:
    def esc(value: object) -> str:
        return html.escape(str(value))

    lines = []
    for m in result["metrics"]:
        rate = m["mode"] == "absolute"

        def fmt(v: float | None, is_rate: bool) -> str:
            if v is None:
                return "—"
            return f"{v:.3%}" if is_rate else f"{v:.2f} ms"

        diff = m["change"]
        unit = " 个百分点" if rate else "%"
        change = "—" if diff is None else f"{diff * 100:+.2f}{unit}"
        lines.append(
            f"<tr><td>{esc(m['name'])}</td><td>{fmt(m['before'], rate)}</td>"
            f"<td>{fmt(m['after'], rate)}</td><td>{change}</td>"
            f"<td>{m['limit'] * 100:g}{unit}</td><td>{esc(m['status'])}</td></tr>"
        )
    evidence = "".join(
        f"<li>第 {r['round']} 轮 · {esc(r['role'])} · "
        f'<a href="{esc(r["id"])}/report.json">{esc(r["id"])}</a> · '
        f"{esc(r['validity'])} / {esc(r['outcome'])}</li>"
        for r in result["runs"]
    )
    return f"""<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>TestOS · 性能回归</title><style>
    body{{background:#091322;color:#dfebfa;font:16px/1.65 system-ui;
    max-width:1080px;margin:5% auto;padding:2%}}
    a,h1{{color:#6de4d3}}table{{width:100%;border-collapse:collapse}}
    th,td{{padding:12px;text-align:left;border-bottom:1px solid #345}}section{{overflow:auto}}
    small{{letter-spacing:.12em}}li{{overflow-wrap:anywhere}}p{{color:#bfd0e6}}</style>
    <small>TESTOS / LOCAL · 本地只读样例</small>
    <h1>订单查询 · {esc(result["gate"])}</h1>
    <p>交替运行 {result["rounds"]} 轮，使用各轮指标的中位数。候选版本故意增加查询延迟。
    结果只适用于本机样例，不代表客户系统容量或统计显著性。</p>
    <section><table><tr><th>指标</th><th>基线</th><th>候选</th><th>变化</th><th>允许增幅</th>
    <th>判定</th></tr>{"".join(lines)}</table></section>
    <p>{esc(" · ".join(result["warnings"]))}</p><h2>运行证据</h2>
    <a href="plan.json">固定计划</a> · <a href="comparison.json">对比数据</a>
    <ol>{evidence}</ol></html>"""


def run_lab(folder: Path, rounds: int) -> Record:
    from testos_k6.plugin import K6Adapter

    if not 2 <= rounds <= 10:
        raise ValueError("Choose 2 to 10 paired rounds")
    adapter = K6Adapter()
    probe = adapter.probe()
    if not probe.available or not probe.fingerprint or not probe.version:
        raise ValueError("Set K6_BIN to a working local k6 executable")
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    with LocalServer(("127.0.0.1", 0), Orders) as server:
        origin = f"http://127.0.0.1:{server.server_port}"

        def authorize(url: str) -> None:
            if url not in {origin + "/session", origin + "/orders"}:
                raise PermissionError("Outside local order fixture")

        plan = PerformanceScenario.model_validate(
            dict(
                id="local-order-comparison",
                environment="local",
                target="loopback-orders",
                authorization="local-reference-only",
                dataset="synthetic-readonly-v1",
                target_url=origin + "/session",
                stages=[dict(duration="4s", target=2)],
                repetition=dict(runs=rounds),
                measurement=dict(min_samples=4),
                driver_options=dict(
                    session_field="customerId",
                    min_workflows=2,
                    min_participating_vus=2,
                    operations=[
                        dict(id=name, path="/" + name, contains="ready")
                        for name in ("session", "orders")
                    ],
                ),
                slo=[
                    dict(metric="workflow_failed", expression="rate<=0"),
                    dict(metric="operation_orders", expression="p(95)<500"),
                ],
            )
        )
        spec = plan.model_dump(mode="json")
        request = ExecutionRequest(kind="performance", spec=spec)
        adapter.validate(request)
        variants = {"orders-v1": 0.025, "orders-v2": 0.125}
        _save(
            folder / "plan.json",
            dict(
                spec=spec,
                plan_hash=fingerprint(spec),
                delay_seconds=variants,
                data_policy="fresh synthetic cookie per workflow; no writes",
                purpose="synthetic calibration only",
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for i, version in enumerate(list(variants) * rounds):
                server.delay = variants[version]
                rid = f"{i + 1:02d}-{version}"
                directory = folder / rid
                ctx = DriverContext(
                    run_id=rid,
                    workdir=directory,
                    deadline=datetime.now(UTC) + timedelta(seconds=45),
                    authorize_url=authorize,
                )
                adapter.prepare(ctx)
                binding = dict(
                    driver_id="k6",
                    driver_version=adapter.manifest.version,
                    engine_version=probe.version,
                    engine_fingerprint=probe.fingerprint,
                    configuration_hash=fingerprint(spec),
                    node_id="loopback",
                )
                run: Record = dict(
                    id=rid,
                    environment=plan.environment,
                    execution_binding=binding,
                    started_at=datetime.now(UTC).isoformat(),
                    execution_status="ERROR",
                    validity="INVALID",
                    outcome="NOT_ASSESSED",
                    release_decision="UNDECIDED",
                )
                report: Record = {"run": run}
                try:
                    if adapter.probe().fingerprint != probe.fingerprint:
                        raise ValueError("Engine changed")
                    result = adapter.execute(ctx, request)
                    obs = result.performance
                    if result.error or obs is None:
                        raise ValueError("Engine failed")
                    verdict = decide(obs, plan.slo, performance_validity(plan, obs))
                    run.update(
                        execution_status="COMPLETED",
                        validity=verdict.validity.value,
                        outcome=verdict.outcome.value,
                        release_decision=verdict.release_decision.value,
                        reasons=verdict.reasons,
                    )
                    report["observations"] = obs.model_dump(mode="json")
                except (OSError, RuntimeError, ValueError) as exc:
                    run["reasons"] = [type(exc).__name__]
                finally:
                    adapter.cleanup(ctx)
                run["finished_at"] = datetime.now(UTC).isoformat()
                _save(directory / "report.json", report)
                rows.append(
                    dict(spec=spec, report=report, version=version, deployment="LOCAL_FIXTURE")
                )
                if run["execution_status"] == "ERROR":
                    break
        finally:
            server.shutdown()
            thread.join()
    comparison = compare_series(spec, rows, local_fixture=True)
    comparison["scope"] = "synthetic_loopback_only"
    _save(folder / "comparison.json", comparison)
    (folder / "report.html").write_text(_page(comparison), encoding="utf8")
    return comparison
