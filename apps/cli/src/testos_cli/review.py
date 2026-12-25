"""Project review CLI. The offline workbench shares the same execution engine."""

import json
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer
from testos_contracts.verification import VerificationResult

from .accept import ask_model
from .project_engine import run as run
from .project_engine import save_scan
from .project_history import history
from .project_scan import scan, summary
from .review_methods import proposals

Record = dict[str, Any]


def generate(
    root: Path, ai_rule: int | None = None, *, mutation: bool = False
) -> tuple[Record, Path]:
    root = root.resolve(strict=True)
    data = scan(root)
    if ai_rule is not None:
        if not 1 <= ai_rule <= len(data["rules"]):
            raise ValueError("请选择已扫描的需求序号")
        item = data["rules"][ai_rule - 1]
        typer.echo(json.dumps(item, ensure_ascii=False))
        data["ai_draft"] = ask_model(item["text"])
        data["ai_oracles"] = proposals(item, data["ai_draft"])
    return data, save_scan(root, data, mutation=mutation)


def register_review(app: typer.Typer) -> None:
    @app.command("review")
    def review(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        ai_rule: int | None = None,
        history_for: str | None = None,
        mutation: bool = typer.Option(
            False, "--mutation", help="Pin static integer checks without importing project code."
        ),
        replay: str | None = typer.Option(None, "--run"),
    ) -> None:
        """Inspect without execution. Replay only a reviewed plan in a trusted Python project."""
        try:
            if mutation and (history_for or replay):
                raise ValueError("仅生成新计划时使用 --mutation")
            if history_for:
                if replay or ai_rule is not None:
                    raise ValueError("历史查询不执行计划或调用模型")
                typer.echo(json.dumps(history(folder.resolve(), history_for), indent=2))
                return
            if replay is None:
                data, path = generate(folder, ai_rule, mutation=mutation)
                typer.echo(summary(data))
                for i, item in enumerate(data["rules"], 1):
                    typer.echo(f"{i} · {item['source']}:{item['line']} · {item['text']}")
                if "ai_draft" in data:
                    typer.echo(
                        json.dumps(
                            {"proposal": data["ai_draft"]["result"], "sources": data["ai_oracles"]},
                            ensure_ascii=False,
                        )
                    )
                typer.echo(str(path))
                if mutation:
                    if not data["mutation"] or data["truncated"]:
                        raise ValueError("缺少可固定的整数断言，或扫描达到上限")
                    typer.echo("仅静态核对已选断言。审查计划后运行，变异结果不判定业务对错。")
                    typer.echo(f'testos review "{folder.resolve()}" --run {path.parent.name}')
                elif data["cases"]:
                    typer.echo("仅可信项目，导入 Python 会执行项目代码。审查计划后运行")
                    typer.echo(f'testos review "{folder.resolve()}" --run {path.parent.name}')
                return
            if ai_rule is not None:
                raise ValueError("固定复测不调用模型")
            result, path = run(folder, replay)
            VerificationResult.model_validate(result["verification"])
            typer.echo(json.dumps(result["counts"]))
            if "mutation" in result:
                typer.echo("仅判定固定断言，不代表完整业务验收。")
                typer.echo(json.dumps(result["evidence"], ensure_ascii=False))
            for c in result["cases"]:
                if c["status"] != "PASS":
                    typer.echo(json.dumps(c, ensure_ascii=False))
            typer.echo(f"{result['gate']} · {path}")
            raise typer.Exit({"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[result["gate"]])
        except (ValueError, OSError, RecursionError, httpx.HTTPError) as exc:
            typer.echo(f"INCONCLUSIVE · {exc}", err=True)
            raise typer.Exit(2) from exc
