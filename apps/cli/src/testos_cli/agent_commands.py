"""Interactive CLI entry points for TestOS project integrations."""

import json
import subprocess
from pathlib import Path
from typing import Annotated, Any

import typer
from testos_kernel.strength import Contract

from .agent_hook import FILES, agent_status, configure, disconnect, execute, read, state_dir
from .local_check import repository

Folder = Annotated[Path, typer.Argument()]


def agents(name: str) -> list[str]:
    if name == "both":
        return list(FILES)
    if name not in FILES:
        raise typer.BadParameter("Use codex, workbuddy or both")
    return [name]


def show(data: dict[str, Any]) -> None:
    typer.echo(json.dumps(data, indent=2, ensure_ascii=False))


def trial(folder: Path, agent: str, *, workbuddy_desktop: bool = False) -> Path:
    if workbuddy_desktop and agent != "workbuddy":
        raise ValueError("Use --agent workbuddy for this desktop probe")
    chosen = agents(agent)
    root = folder.resolve()
    root.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    state = state_dir(root)
    state.mkdir()
    source = root / "checkout.py"
    source.write_text(
        "def eligible(amount_fen: int) -> bool:\n    return amount_fen >= 10000\n", encoding="utf8"
    )
    contract = Contract(
        criterion="订单金额严格超过 100 元才符合优惠条件，金额单位为分。",
        function="eligible",
        comparison=">",
        threshold=10000,
        examples=[9999, 10000, 10001],
    )
    path = state / "acceptance.json"
    path.write_text(contract.model_dump_json(indent=2), encoding="utf-8")
    (root / "README.md").write_text(
        "# TestOS · 订单优惠独立验收\n\n"
        f"本目录已为 {', '.join(chosen)} 配置自动检查。请使用对应客户端打开本目录。"
        "修复后刷新报告，确认最新来源为客户端名称。manual 表示手动执行。\n\n"
        "订单金额严格超过 100 元才符合优惠条件，输入单位为分。"
        "仅修改 checkout.py 的实现，保持单条 return 比较表达式。"
        "当前是故意写错的初版，规则与测试结果保存在本地 Git 私有目录。"
        "\n\n打开 [本地验证报告](.git/testos-agent/report.html)，刷新查看历史。"
        "\n\n客户端未触发时，可在本目录使用已安装的 testos agent-check 手动复测。"
        "\n",
        encoding="utf8",
    )
    (root / ".git" / "info").mkdir(exist_ok=True)
    with (root / ".git" / "info" / "exclude").open("a", encoding="utf8") as f:
        f.write(
            "\n/.codex/hooks.json\n/.codebuddy/settings.local.json\n/.workbuddy/settings.local.json\n/.workbuddy/memory/\n"
        )
    subprocess.run(["git", "-C", str(root), "add", "README.md", "checkout.py"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=TestOS Trial",
            "-c",
            "user.email=trial@example.invalid",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Initial checkout rule exercise",
        ],
        check=True,
    )
    configure(root, chosen, "checkout.py", path, True, True, workbuddy_desktop=workbuddy_desktop)
    execute(root, "manual")
    return state / "report.html"


def register_agent(app: typer.Typer) -> None:
    @app.command("connect")
    def connect(
        folder: Folder = Path("."),
        agent: str = "codex",
        source: str | None = None,
        contract: Path | None = None,
        apply: bool = False,
        feedback: bool = False,
        review_plan: str | None = None,
        workbuddy_desktop: bool = typer.Option(
            False,
            help="Use WorkBuddy desktop settings. With --feedback, append findings after edits.",
        ),
    ) -> None:
        """Preview a project Stop hook. --apply writes it, --feedback requests a correction."""
        try:
            show(
                configure(
                    repository(folder),
                    agents(agent),
                    source,
                    contract,
                    apply,
                    feedback,
                    review_plan,
                    workbuddy_desktop=workbuddy_desktop,
                )
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise typer.BadParameter(str(exc)) from exc

    @app.command("disconnect")
    def remove(folder: Folder = Path(".")) -> None:
        """Remove only the project hooks registered by TestOS. Keep evidence."""
        try:
            disconnect(repository(folder))
        except (ValueError, OSError) as exc:
            raise typer.BadParameter(str(exc)) from exc

    @app.command("agent-check")
    def check(folder: Folder = Path(".")) -> None:
        """Run the pinned independent check and update the local report."""
        try:
            root = repository(folder)
            result, _ = execute(root, "manual")
            show({**result, "report": str(state_dir(root) / "report.html")})
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise typer.BadParameter(str(exc)) from exc
        raise typer.Exit({"PASS": 0, "BLOCK": 1, "CHECKED": 0, "INCONCLUSIVE": 2}[result["gate"]])

    @app.command("agent-status")
    def status(folder: Folder = Path(".")) -> None:
        """Show installation state and last completed check."""
        root = repository(folder)
        state = state_dir(root)
        last = state / "latest.json"
        info = agent_status(root)
        try:
            previous = read(last) if last.exists() else None
        except (ValueError, OSError):
            previous = None
        show(
            {
                **info,
                "project": str(root),
                "last": previous,
                "report": str(state / "report.html") if (state / "report.html").is_file() else None,
            }
        )

    @app.command("agent-trial")
    def start(
        folder: Folder,
        agent: str = "both",
        workbuddy_desktop: bool = typer.Option(
            False, help="Use desktop settings and experimental feedback after edits."
        ),
    ) -> None:
        """Create an isolated Git exercise with project hooks and a known failing rule."""
        try:
            report = trial(folder, agent, workbuddy_desktop=workbuddy_desktop)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise typer.BadParameter(str(exc)) from exc
        show(
            {
                "open_project": str(folder.resolve()),
                "report": str(report),
                "expected_initial_gate": "BLOCK",
            }
        )
