"""Local interactive entry point. Project scripts run only on explicit request."""

import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from .agent_hook import agent_status, configure, digest, disconnect, read, state_dir, write
from .local_acceptance import assess, explain, policy_for
from .local_check import discover, inspect_changes, repository

echo = typer.echo


def describe(root: Path) -> tuple[str, list[str]]:
    info = discover(root)
    kinds = set(info["modules"].values())
    suites = ["pytest"] if "pytest" in info["detected"] else []
    for name in info["modules"]:
        if Path(name).name != "package.json":
            continue
        path = root / name
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 1000000:
            continue
        try:
            package = read(path)
        except ValueError:
            continue
        if any(
            "next" in (package.get(k) or {})
            for k in ("dependencies", "devDependencies")
            if isinstance(package.get(k), dict)
        ):
            kinds.discard("Node.js")
            kinds.add("Next.js")
        scripts = package.get("scripts")
        if name == "package.json" and isinstance(scripts, dict) and scripts.get("test"):
            suites.append("npm")
    return " + ".join(sorted(kinds)) or "未识别", suites


def connection(root: Path, state: Path) -> str:
    path = state / "policy.json"
    if not path.exists():
        return "未连接 · 选择 3 接入"
    info = agent_status(root)
    if not info["connected"]:
        return "配置不一致 · 请检查项目 Hook 和 Python 路径"
    names = " / ".join({"codex": "Codex", "workbuddy": "WorkBuddy Code"}[a] for a in info["agents"])
    if info["status"] == "STALE":
        return names + " · 代码或证据已变化，尚无当前版本的自动检查结论"
    if info["status"] not in ("CURRENT", "NO_CHECK"):
        return names + " · 正在验证或缺少可核对的记录"
    if info["events"]:
        clients = ", ".join(info["events"])
        return f"{names} · 已收到事件 {clients} · 当前检查 {info['current_gate']}"
    return names + " · 配置已写入，尚未确认自动触发"


def command(root: Path, suite: str) -> list[str]:
    if suite == "pytest":
        local = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        return [str(local) if local.is_file() else sys.executable, "-m", "pytest", "-q"]
    if suite == "npm":
        return ["npm.cmd" if os.name == "nt" else "npm", "test"]
    raise ValueError("未找到可运行的测试套件")


def run_suite(root: Path, suite: str) -> tuple[int, str]:
    args = command(root, suite)
    echo(f"正在执行 {suite} · 最长 10 分钟，请稍候…")
    with tempfile.TemporaryFile() as log:
        try:
            process = subprocess.run(
                args,
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=600,
            )
        except subprocess.TimeoutExpired:
            return 2, "测试超过 10 分钟，请检查是否进入交互模式。"
        except OSError:
            return 2, "无法启动测试工具，请检查项目依赖和可执行文件。"
        log.seek(max(0, log.tell() - 16000))
        tail = log.read().decode("utf8", errors="replace")
    lines = tail.splitlines()
    if process.returncode:
        echo("\n".join(lines[-20:]))
    counts = re.findall(
        r"\b\d+ (?:passed|failed|skipped|errors?|warnings?|xfailed|xpassed)\b",
        lines[-1] if lines else "",
    )
    summary = " · ".join(counts) or f"退出码 {process.returncode}"
    if process.returncode == 5 and suite == "pytest":
        return 2, "未收集到测试，请检查 pytest 配置。"
    return (process.returncode if process.returncode in (0, 1) else 2), summary


def save_report(state: Path, result: dict[str, Any]) -> None:
    history = state / "local-runs"
    history.mkdir(parents=True, exist_ok=True)
    write(history / (str(time.time_ns()) + ".json"), json.dumps(result, ensure_ascii=False))
    cards = []
    for path in sorted(history.glob("*.json"), reverse=True)[:20]:
        row = read(path)
        title, summary, stamp, snapshot = (
            html.escape(str(row[k])) for k in ("title", "summary", "time", "snapshot")
        )
        detail = ""
        if row.get("acceptance"):
            raw = json.dumps(row["acceptance"], ensure_ascii=False, indent=2)
            detail = (
                "<details><summary>验收依据与反例</summary><pre style='white-space:pre-wrap;"
                "overflow-wrap:anywhere'>" + html.escape(raw) + "</pre></details>"
            )
        cards.append(
            f"<article><small>{stamp} · {snapshot[:12]}</small>"
            f"<h2>{title}</h2>{summary}{detail}</article>"
        )
    write(
        state / "local.html",
        """<!doctype html><html lang=zh><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>TestOS · 本地测试</title>
<style>body{font:16px/1.6 system-ui;margin:5vh auto;padding:18px;max-width:760px;
background:#0c1321;color:#e5efff}article{border:1px solid #31405b;border-radius:16px;
background:#152238;margin:16px 0;padding:20px}h2{margin:6px 0}small{color:#9acbe9}</style>
<h1>TestOS · 本地测试</h1>最近 20 次 · 仅代表本次检查范围，未评估全部业务需求。
"""
        + "".join(cards)
        + "</html>",
    )


def verify(root: Path, suite: str, snapshot: dict[str, Any]) -> int:
    start = time.monotonic()
    state = state_dir(root)
    policy = policy_for(root, state)
    acceptance = assess(root, policy)
    checks = snapshot["checks"]
    bad = [c for c in checks if c["status"] == "INVALID_SYNTAX"]
    if bad:
        code, summary = 1, "语法错误 · " + ", ".join(c["file"] for c in bad)
        label = "语法检查"
    elif suite:
        code, summary = run_suite(root, suite)
        label = "综合验收" if acceptance is not None else suite
        if acceptance is not None:
            summary = f"{suite} {summary}"
    elif acceptance is not None:
        label = "独立验收"
        code, summary = 0, "仅检查固定规则与变更语法"
    else:
        count = sum(c["status"] == "VALID_SYNTAX" for c in checks)
        code = 2
        summary = f"已检查 {count} 个文件，未覆盖 {len(checks) - count} 个文件，未执行项目测试"
        label = "语法检查"
    changed = snapshot["snapshot"] != inspect_changes(root)["snapshot"]
    if policy_for(root, state) != policy or (changed and acceptance is not None):
        acceptance = {"gate": "INCONCLUSIVE", "gap": "执行期间项目或验收配置发生变化，请复核。"}
        code = 2
    if acceptance is not None:
        summary += " · " + explain(acceptance)
        if acceptance["gate"] == "BLOCK":
            code = 1
        elif acceptance["gate"] != "PASS" and code == 0:
            code = 2
    if changed:
        code = 2
        summary += " · 测试期间代码已改变，请重新测试"
    verdict = ["通过", "失败", "未完成"][code]
    title = f"{root.name} · {label} {verdict}"
    result = dict(
        title=title,
        summary=f"{summary} · {time.monotonic() - start:.1f} 秒",
        snapshot=snapshot["snapshot"],
        time=datetime.now().astimezone().isoformat(timespec="seconds"),
        exit_code=code,
        acceptance=acceptance,
    )
    save_report(state, result)
    echo(f"\n{title}  {result['summary']}\n报告  {state / 'local.html'}")
    return code


def watch(root: Path, suite: str) -> None:
    echo("自动测试已开启 · 首次运行后监听稳定变更 · Ctrl+C 返回")
    previous = emitted = ""
    try:
        while True:
            snapshot = inspect_changes(root)
            current = snapshot["snapshot"]
            if current == previous and current != emitted:
                if verify(root, suite, snapshot) == 2:
                    echo("结果未确定，已暂停监听。")
                    return
                emitted = current
                echo("正在等待文件变化…")
            previous = current
            time.sleep(2)
    except KeyboardInterrupt:
        echo("\n监听已停止。")


def connect(root: Path, state: Path) -> None:
    if (state / "policy.json").exists():
        echo(connection(root, state))
        echo("请在客户端审核项目 Hook 并开启新会话。任务结束后检查变更语法，不运行项目脚本。")
        if typer.confirm("断开本项目现有连接？保留历史报告", default=False):
            disconnect(root)
        return
    choice = typer.prompt("1 Codex   2 WorkBuddy Code   0 返回", default="0")
    if choice not in {"1", "2"}:
        return
    agent = "codex" if choice == "1" else "workbuddy"
    preview = configure(root, [agent], None, None, False, True)
    echo(f"写入 {preview['configs'][0]} · 任务结束时检查变更语法，失败时向客户端反馈。")
    echo(preview["commands"][0])
    if typer.confirm("允许写入项目配置", default=False):
        configure(root, [agent], None, None, True, True)
        echo("已写入。请在客户端审核项目 Hook 并开启新会话。")


def reports(state: Path) -> None:
    files = [p for p in (state / "local.html", state / "report.html") if p.is_file()]
    if not files:
        echo("暂无报告，请先选择 1 立即测试。")
        return
    path = files[0]
    if len(files) == 2:
        value = typer.prompt("1 本地测试   2 Agent 检查", default="1")
        if value not in {"1", "2"}:
            return
        path = files[int(value) - 1]
    echo(str(path))
    webbrowser.open(path.as_uri())


def menu(root: Path, run: bool, folder: Path | None = None) -> None:
    kind, suites = describe(root)
    state = state_dir(root)
    settings = state / "local-settings.json"
    preferred = read(settings).get("suite") if settings.exists() else None
    suite = preferred if preferred in suites else next(iter(suites), "")
    if run:
        raise typer.Exit(verify(root, suite, inspect_changes(root)))
    while True:
        echo(f"\n  TestOS   /   本地测试工作台\n\n  当前项目    {root}")
        policy = policy_for(root, state)
        scope_label = suite or "变更语法"
        if policy is not None:
            scope_label += " + 独立验收" if policy else " + 规则待复核"
        echo(f"  项目类型    {kind}\n  测试范围    {scope_label}")
        echo(f"  开发工具    {connection(root, state)}")
        history = sorted((state / "local-runs").glob("*.json"))
        if history:
            last = read(history[-1])
            stale = last["snapshot"] != inspect_changes(root)["snapshot"]
            previous = (last.get("acceptance") or {}).get("digest")
            stale = stale or previous != (digest(policy) if policy is not None else None)
            echo(f"  上次测试    {last['title']} · {last['summary']}")
            if stale:
                echo("              代码已有变化，建议重新测试。")
        else:
            echo("  本地测试    尚未运行 · 选择 1 开始")
        echo(
            "\n  [1] 立即测试       [2] 开启自动测试\n"
            "  [3] 开发工具连接   [4] 查看报告\n"
            "  [5] 测试设置       [6] 独立验收\n  [7] 项目中心       [0] 退出\n"
        )
        choice = typer.prompt("请选择", default="0")
        if choice == "0":
            return
        if choice in {"1", "2"}:
            if suite:
                echo("将以当前用户权限执行 " + subprocess.list2cmdline(command(root, suite)))
                scope = "包括后续变更的代码，直到停止监听" if choice == "2" else "仅本次"
                if not typer.confirm(f"信任本项目并运行测试（{scope}）", default=False):
                    continue
            if choice == "1":
                verify(root, suite, inspect_changes(root))
            elif suite or policy:
                watch(root, suite)
            else:
                echo("未发现 pytest 或根目录 npm test，暂时无法启动自动测试。")
        elif choice == "3":
            connect(root, state)
        elif choice == "4":
            reports(state)
        elif choice == "7":
            from .project_center import inspect, overview

            echo(overview(inspect(root)))
        elif choice == "6":
            import httpx

            from .accept import accept

            try:
                ai = typer.confirm("使用已配置的 AI 服务生成验收草案", default=False)
                target = (folder or root).resolve()
                if (
                    target == root
                    and (root / "examples/erp/erp.py").is_file()
                    and typer.confirm("使用 ERP-017 示例（只执行本地模拟订单）", default=True)
                ):
                    target = root / "examples/erp"
                accept(target, None, ai, None)
            except typer.Abort:
                echo("已取消。")
            except (OSError, ValueError, KeyError, httpx.HTTPError) as exc:
                echo(f"证据不足 · {exc}")
        elif choice == "5":
            echo("本地报告保存在 Git 私有目录。自动测试仅在本次终端内运行。")
            if suites:
                value = typer.prompt("测试套件 " + " / ".join(suites), default=suite)
                if value in suites:
                    suite = value
                    state.mkdir(exist_ok=True)
                    write(settings, json.dumps({"suite": suite}))
                else:
                    echo("未检测到该套件，设置未更改。")
            else:
                echo("暂无可用套件。")
        else:
            echo("请选择 0 到 7。")


def register_start(app: typer.Typer) -> None:
    @app.command("start")
    def start(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        run: bool = typer.Option(
            False, "--run", help="Execute trusted project tests once and exit."
        ),
    ) -> None:
        """Open the local test menu. --run authorizes local project code execution."""
        try:
            root = repository(folder)
        except typer.BadParameter:
            if run:
                echo("请指定 Git 项目路径，例如 testos start ./my-project --run")
                raise typer.Exit(2) from None
            default = os.getenv("TESTOS_START_FOLDER")
            selected = typer.prompt("当前目录不是 Git 项目，请输入项目路径", default=default)
            folder = Path(selected.strip('"'))
            root = repository(folder)
        try:
            menu(root, run, folder)
        except (OSError, ValueError, subprocess.SubprocessError, KeyError) as exc:
            echo(f"无法完成操作，请检查项目路径、权限和本地配置。{exc}")
            raise typer.Exit(2) from exc
