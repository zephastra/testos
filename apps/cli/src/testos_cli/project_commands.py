"""Local project review commands."""

import json
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import httpx
import typer

from .accept import ask_model
from .project_center import inspect, overview, recent
from .project_history import home
from .project_suite import execute
from .review_methods import proposals
from .watch_repair import follow


def plan_rule(result: dict[str, Any], number: int) -> Path:
    if not 1 <= number <= len(result["rules"]):
        raise ValueError("请选择本次扫描的需求序号")
    rule = result["rules"][number - 1]
    typer.echo(f"{rule['source']}:{rule['line']} · {rule['text']}")
    response = ask_model(rule["text"])
    examples = proposals(rule, response)
    if not examples:
        raise ValueError("模型未提供有依据的补充用例")
    draft = {
        "snapshot": result["snapshot"],
        "suite": result["suite"]["id"],
        "rule": rule,
        "status": "UNCONFIRMED",
        "examples": examples,
        "model": response.get("model"),
        "gaps": response["result"].get("gaps", []),
    }
    dest = home(Path(result["root"])) / "drafts"
    dest.mkdir(exist_ok=True, parents=True)
    path = dest / f"draft-{uuid4().hex}.json"
    with path.open("x", encoding="utf8") as stream:
        json.dump(draft, stream, ensure_ascii=False, indent=2)
    return path


def register_center(app: typer.Typer) -> None:
    @app.command("watch-repair")
    def watch_repair(
        plan: str, folder: Annotated[Path, typer.Argument()] = Path("."), seconds: int = 120
    ) -> None:
        """Wait for a trusted repair and replay one fixed regression scope."""
        from .project_suite import checked_suite

        try:
            scope = checked_suite(folder.resolve(), plan)
            typer.echo(json.dumps(scope["cases"], ensure_ascii=False, indent=2))
            typer.confirm(
                f"允许 {seconds} 秒内以当前权限复测一次可信代码？副本不提供安全沙箱",
                default=False,
                abort=True,
            )
            result, path = follow(folder, plan, seconds)
            typer.echo(f"{result['gate']} · {path}")
            raise typer.Exit({"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[result["gate"]])
        except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
            typer.echo(f"INCONCLUSIVE · {exc}", err=True)
            raise typer.Exit(2) from exc

    @app.command("driver-check")
    def driver_check() -> None:
        """Load only trusted installed driver entry points and validate registrations."""
        from testos_driver_sdk import discover_drivers

        registry = discover_drivers()
        typer.echo(
            json.dumps(
                {
                    "registered": registry.list(),
                    "failed": sorted(registry.errors),
                    "scope": "registration only",
                }
            )
        )
        if registry.errors or not registry.list():
            raise typer.Exit(2)

    @app.command("project")
    def project(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        base: str = "HEAD",
        python: Path | None = None,
        ai_rule: int | None = None,
        replay: Annotated[str | None, typer.Option("--run")] = None,
        listing: Annotated[bool, typer.Option("--list")] = False,
        machine: Annotated[bool, typer.Option("--json")] = False,
    ) -> None:
        """Index local project assets and recommend tests. Only --run executes trusted tests."""
        try:
            if ai_rule is not None and (replay is not None or listing or machine):
                raise ValueError("AI 草案需要单独预览和确认，不能与复测或机器输出组合")
            if replay is not None:
                if listing or base != "HEAD" or python is not None:
                    raise ValueError("复测时不可更换基线或列出项目")
                report, path = execute(folder, replay)
                if not machine:
                    for case in report["cases"]:
                        run = case["runs"][0]
                        typer.echo(
                            f"{case['driver']} · {len(case['tests'])} 文件"
                            f" · {run.get('tests', 0)} 用例"
                            f" · {case['test']} · {run.get('reason', case['status'])}"
                        )
                    for gap in report["gaps"]:
                        typer.echo(f"未覆盖 · {gap}")
                typer.echo(
                    json.dumps(report, ensure_ascii=False)
                    if machine
                    else f"{report['gate']} · {report['counts']} · {path}"
                )
                raise typer.Exit({"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[report["gate"]])
            if listing:
                items = recent()
                typer.echo(
                    json.dumps(items, ensure_ascii=False, indent=2)
                    if machine
                    else "\n".join(r["root"] for r in items) or "尚无本地项目"
                )
                return
            result = inspect(folder, base, python=str(python.absolute()) if python else None)
            typer.echo(
                json.dumps(result, ensure_ascii=False, indent=2) if machine else overview(result)
            )
            if ai_rule is not None:
                path = plan_rule(result, ai_rule)
                typer.echo(path.read_text(encoding="utf8"))
                typer.echo(str(path))
            elif not machine:
                for i, rule in enumerate(result["rules"][:10], 1):
                    typer.echo(f"{i} · {rule['source']}:{rule['line']} · {rule['text']}")
            if not machine and result["suite"]["cases"]:
                from .project_suite import checked_suite

                scope = checked_suite(folder, result["suite"]["id"])
                for case in scope["cases"]:
                    if case["driver"] == "django":
                        typer.echo(
                            f"Django · {case['settings'] or '最小配置'} · {case['database']}"
                        )
                        typer.echo(", ".join(case["tests"]))
                runtime = result["suite"]["runtime"]
                if runtime:
                    typer.echo(f"Python · {runtime['python']}")
                typer.echo("只在可信项目审查计划后运行，临时副本不提供安全沙箱。")
                typer.echo(result["suite"]["path"])
                typer.echo(f'testos project "{folder.resolve()}" --run {result["suite"]["id"]}')
        except (OSError, ValueError, RecursionError, KeyError, TypeError, httpx.HTTPError) as exc:
            typer.echo(f"无法分析项目 · {exc}", err=True)
            raise typer.Exit(2) from exc
