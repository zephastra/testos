"""Review a requirement once, replay locally and return structured repair evidence."""

import json
import os
import time
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx
import typer

from . import order_lab as lab
from .agent_hook import digest, read, state_dir, write
from .local_acceptance import assess, policy_for
from .local_check import inspect_changes, repository
from .payment import CASES, DRIVER, RULE, checksum, replay

Record = dict[str, Any]
INTEGER = "integer-predicate/v1"
LABELS = ["正常支付", "原样重试", "换通知 ID 重试", "跨订单交错重试"]


def ask_model(requirement: str) -> Record:
    url = os.getenv("TESTOS_API_URL", "http://localhost:8000").rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" and not (
        parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ValueError("远程 TestOS API 必须使用 HTTPS。")
    token = os.getenv("TESTOS_ACCESS_TOKEN")
    if not token:
        raise ValueError("AI 规划需要已登录的 TESTOS_ACCESS_TOKEN。")
    payload = {"requirement": requirement}
    typer.echo(f"将向 {url} 发送需求原文，不包含源码。")
    typer.confirm("确认需求不含敏感信息并预览模型服务", abort=True)
    with httpx.Client(
        base_url=url + "/",
        timeout=90,
        trust_env=False,
        headers={"Authorization": "Bearer " + token},
    ) as client:
        path = "requirements/intent"
        preview = client.post(path, json=payload).raise_for_status().json()
        typer.echo(f"{preview['endpoint']} · {preview['model']}")
        typer.confirm("确认发送需求，调用一次模型生成草案", abort=True)
        payload["approved_digest"] = preview["digest"]
        result: Record = client.post(path, json=payload).raise_for_status().json()
        return result


def propose(folder: Path, text: str, ai: bool) -> Record:
    root = repository(folder)
    folder = folder.resolve()
    state = state_dir(root)
    text = text.strip()
    if not 1 <= len(text) <= 1000:
        raise ValueError("需要 1 至 1000 字的需求。")
    policy = policy_for(root, state)
    suggestion = ask_model(text) if ai else None
    driver = "manual"
    if policy and text == policy["rule"]["criterion"]:
        driver = INTEGER
    elif text == lab.RULE:
        driver = lab.DRIVER
    elif text == RULE:
        driver = DRIVER
    if suggestion:
        typer.echo(json.dumps(suggestion["result"], indent=2, ensure_ascii=False))
        suggested = suggestion["result"]["driver"]
        if suggested in (DRIVER, lab.DRIVER) and driver == "manual":
            driver = suggested
        if suggestion["result"]["gaps"] or suggested != driver:
            driver = "manual"
    plan: Record = {
        "requirement": text,
        "driver": driver,
        "review": suggestion,
        "folder": folder.relative_to(root).as_posix(),
    }
    if driver == lab.DRIVER:
        checksum(folder / "erp.py")
        plan.update(
            rule=lab.RULE,
            conditions=lab.PLAN,
            load_hash=checksum(folder / "load.js"),
            database="PostgreSQL" if os.getenv("TESTOS_LAB_PG_PORT") else "SQLite",
            cache="Redis" if os.getenv("TESTOS_LAB_REDIS") else "Memory",
        )
    elif driver == DRIVER:
        checksum(folder / "payment.py")
        plan.update(rule=RULE, cases=CASES, initial_stock=10, ack=200)
    elif driver == INTEGER and policy:
        plan.update(rule=policy["rule"], policy=digest(policy))
    else:
        raise ValueError("缺少可核对的规则、驱动或数据。请人工确认，不能自动放行。")
    return plan


def describe_failure(report: Record) -> str:
    for row in report.get("cases", []):
        for step in row["steps"]:
            if step["issues"]:
                return (
                    f"{row['case']} · {step['event']} · ACK {step['status']} · "
                    f"库存 {step['stock']}（应为 {step['expected_stock']}），"
                    f"发货 {len(step['shipments'])} 次"
                    f"（应为 {len(step['expected_shipments'])} 次）。"
                )
    for item in report.get("evidence", {}).get("counterexamples", []):
        return f"输入 {item['input']}，预期 {item['expected']}，实际 {item['actual']}。"
    return ""


def execute_plan(folder: Path, identifier: str, fixed: bool = False) -> Record:
    folder = folder.resolve()
    root = repository(folder)
    state = state_dir(root)
    if len(identifier) != 64 or not all(c in "0123456789abcdef" for c in identifier):
        raise ValueError("请使用批准时显示的完整计划指纹。")
    directory = state / "acceptance" / identifier
    path = directory / "plan.json"
    plan = read(path)
    if digest(plan) != identifier or plan["folder"] != folder.relative_to(root).as_posix():
        raise ValueError("计划或执行目录已改变，请重新确认。")
    before = inspect_changes(root)
    if fixed and plan["driver"] != lab.DRIVER:
        raise ValueError("只有参考 ERP 提供预置修复对照。")
    if plan["driver"] == lab.DRIVER:
        if (
            plan["conditions"] != lab.PLAN
            or checksum(folder / "load.js") != plan["load_hash"]
            or plan["database"] != ("PostgreSQL" if os.getenv("TESTOS_LAB_PG_PORT") else "SQLite")
            or plan["cache"] != ("Redis" if os.getenv("TESTOS_LAB_REDIS") else "Memory")
        ):
            raise ValueError("驱动、数据环境或负载脚本已改变，请重新确认。")
        result = lab.run_lab(folder, fixed)
    elif plan["driver"] == DRIVER and plan["cases"] == json.loads(json.dumps(CASES)):
        result = replay(folder / "payment.py")
    elif plan["driver"] == INTEGER:
        policy = policy_for(root, state)
        if not policy or digest(policy) != plan["policy"]:
            raise ValueError("固定验收规则已变化。")
        result = assess(root, policy) or {"gate": "INCONCLUSIVE"}
        result["driver"] = INTEGER
    else:
        raise ValueError("验收驱动或样本版本不匹配。")
    if (
        digest(read(path)) != identifier
        or inspect_changes(root)["snapshot"] != before["snapshot"]
        or (plan["driver"] == INTEGER and policy_for(root, state) != policy)
    ):
        result["gate"] = "INCONCLUSIVE"
        result["gap"] = "运行中计划或代码已改变"
    previous = sorted(directory.glob("run-*.json"))
    last = next(
        (
            entry
            for entry in (read(p) for p in reversed(previous))
            if entry.get("variant") == "candidate"
        ),
        {},
    )
    result.update(
        plan=identifier,
        snapshot=before["snapshot"],
        base=before["base"],
        previous_gate=last.get("gate"),
        previous=last.get("report"),
    )
    if result["gate"] == "BLOCK":
        result["feedback"] = (
            result.get("feedback") or describe_failure(result)
        ) + " 只修复业务实现，保留已批准的规则和样本。"
    result["variant"] = "fixed-control" if fixed else "candidate"
    result["requirement"] = plan["requirement"]
    result["planned_checks"] = plan.get("conditions", {}).get("cases", list(plan.get("cases", {})))
    report = directory / f"run-{time.time_ns()}.json"
    result["report"] = report.name
    write(report, json.dumps(result, ensure_ascii=False, indent=2))
    write(
        directory / ("control-feedback.json" if fixed else "agent-feedback.json"),
        json.dumps(
            {
                "gate": result["gate"],
                "variant": result["variant"],
                "plan": identifier,
                "evidence": report.name,
                "feedback": result.get("feedback") or result.get("gap"),
                "retest": ["testos", "accept", str(folder), "--run", identifier],
            },
            ensure_ascii=False,
            indent=2,
        ),
    )
    from .start import save_report

    save_report(
        state,
        {
            "title": f"{folder.name} · {result['variant']} · {plan['driver']} · {result['gate']}",
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "snapshot": before["snapshot"],
            "summary": result.get("feedback") or result.get("gap") or str(plan["rule"]),
            "acceptance": {**result, "criteria": plan["rule"]},
        },
    )
    typer.echo(f"证据 {report}")
    if not fixed:
        typer.echo(f"Agent 反馈 {directory / 'agent-feedback.json'}")
    else:
        typer.echo("预置对照，不改变候选版本的发布结论。")
    return result


def accept(folder: Path, text: str | None, ai: bool, run: str | None, fixed: bool = False) -> int:
    if fixed and not run:
        raise ValueError("复测必须提供获批的 --run 计划指纹。")
    if run and (text or ai):
        raise ValueError("固定复测不能同时更换需求或重新调用模型。")
    if not run:
        if not text:
            text = typer.prompt(
                "输入需求",
                default=lab.RULE
                if (folder / "erp.py").is_file()
                else RULE
                if (folder / "payment.py").is_file()
                else None,
            )
        plan = propose(folder, str(text), ai)
        run = digest(plan)
        typer.echo(f"计划 {run}\n驱动 {plan['driver']}\n需求 {plan['requirement']}")
        if plan["driver"] == lab.DRIVER:
            typer.echo(lab.RULE)
            typer.echo("Playwright 支付退款 · HTTP 投递延迟消息 · k6 4 并发 24 笔订单 · SQL 对账")
            typer.echo(f"{plan['database']} / {plan['cache']} · 原版与候选版各 25 单 · 测后清理")
            typer.echo(f"本地执行 {folder.resolve()} 下的 erp.py 和 load.js，仅限可信代码。")
        elif plan["driver"] == DRIVER:
            typer.echo(RULE)
            typer.echo(" / ".join(LABELS))
            typer.echo(
                f"执行 {folder.resolve() / 'payment.py'} · 4 个临时 SQLite 库，初始库存 10。"
            )
            typer.echo(
                "每次回调应返回 200，每单一件。执行项目代码具有当前用户权限，仅限可信适配器。"
            )
        else:
            typer.echo(json.dumps(plan["rule"], ensure_ascii=False))
        typer.confirm("确认规则、样本和执行范围并立即测试", abort=True)
        directory = state_dir(repository(folder)) / "acceptance" / run
        directory.mkdir(exist_ok=True, parents=True)
        path = directory / "plan.json"
        if not path.exists():
            write(path, json.dumps(plan, ensure_ascii=False, indent=2))
        typer.echo(f'复测命令  testos accept "{folder.resolve()}" --run {run}')
    result = execute_plan(folder, run, fixed)
    if result["driver"] == lab.DRIVER:
        for row in result["runs"]:
            typer.echo(
                f"{row['stage']} · {row['gate']} · 库存 {row['stock']} / "
                f"{row['expected_stock']} · 账差 {row['difference'] / 100:.2f} 元 · "
                f"P95 {row['load']['p95']:.1f} ms"
            )
        typer.echo("仅评估已确认的业务规则。未设置性能阈值，性能待复核。")
        if not fixed:
            typer.echo(f'查看预置修复对照  testos accept "{folder.resolve()}" --run {run} --fixed')
    typer.echo(f"{result['previous_gate'] or '首次'} → {result['gate']}")
    if result.get("feedback"):
        typer.echo(result["feedback"])
    if result["gate"] == "INCONCLUSIVE":
        typer.echo(result.get("gap") or "证据不足，请检查适配器退出状态、响应和报告。")
    return {"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[result["gate"]]


def register_accept(app: typer.Typer) -> None:
    @app.command("accept")
    def command(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        requirement: str | None = None,
        ai: bool = False,
        fixed: bool = False,
        run: str | None = typer.Option(
            None, help="Replay an approved plan, executing trusted adapter code."
        ),
    ) -> None:
        """Review an independent requirement or replay a pinned acceptance plan."""
        try:
            code = accept(folder, requirement, ai, run, fixed)
        except (ValueError, OSError, KeyError, httpx.HTTPError) as exc:
            typer.echo(f"INCONCLUSIVE · {exc}", err=True)
            raise typer.Exit(2) from exc
        raise typer.Exit(code)
