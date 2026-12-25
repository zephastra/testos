"""Review, explicit trusted replay and scoped follow-up plans."""

import json
import tempfile
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer

from .accept import ask_model
from .project_history import home
from .runtime_review import CHANGES, load, revise, run_runtime, save, write_test

Record = dict[str, Any]


def draft(root: Path, key: str, requirement: str, function: str) -> Path:
    plan, _ = load(root, key)
    folder = home(root) / key
    reports = sorted(folder.glob("runtime-*.json"), key=lambda f: f.stat().st_mtime_ns)
    if not reports:
        raise ValueError("Run the original plan first")
    report = json.loads(reports[-1].read_text(encoding="utf8"))
    if report["plan"] != key or report["report"] != reports[-1].name or plan["supplement"]:
        raise ValueError("Select the original run")
    gaps = sorted({c["original"] for c in report["cases"] if c["outcome"] == "SURVIVED"})
    if not gaps or not set(gaps).issubset(CHANGES) or not requirement.strip() or not function:
        raise ValueError("Need a surviving comparison, requirement and function")
    typer.echo(json.dumps({"requirement": requirement, "operators": gaps}, ensure_ascii=False))
    response = ask_model(requirement, operators=gaps)
    examples = []
    for case in response["result"]["cases"]:
        if not case["basis"].strip() or case["basis"] not in requirement:
            raise ValueError("Unverified basis")
        examples.append(
            dict(
                basis=case["basis"],
                args=json.loads(case["check"]),
                expected=json.loads(case["expected"]),
            )
        )
    if not examples:
        raise ValueError("模型没有提供可执行例子，请复核需求和缺失条件")
    spec = {
        "function": function,
        "requirement": requirement,
        "examples": examples,
        "origin": key,
        "report": report["report"],
        "gaps": response["result"].get("gaps", []),
        "status": "DRAFT",
    }
    with tempfile.TemporaryDirectory() as tmp:
        name = write_test(Path(tmp), {**plan, "supplement": spec})
        typer.echo((Path(tmp) / name).read_text(encoding="utf8"))
    return save(
        root,
        plan["source"],
        plan["test"],
        [n for n in plan["files"] if n not in (plan["source"], plan["test"])],
        plan["limit"],
        plan["focus"],
        spec,
    )


def register_runtime(app: typer.Typer) -> None:
    @app.command("mutate")
    def mutate(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        source: str = "",
        test: str = "",
        include: Annotated[list[str] | None, typer.Option("--include")] = None,
        limit: int = 5,
        line: int | None = None,
        replay: Annotated[str | None, typer.Option("--run")] = None,
        draft_from: str | None = None,
        requirement: str = "",
        function: str = "",
        revise_from: str | None = None,
    ) -> None:
        """Preview a bounded mutation plan. --run executes trusted code with user privileges."""
        try:
            root = folder.resolve(strict=True)
            if (
                (replay or draft_from or revise_from)
                and (source or test or include or line is not None or limit != 5)
                or sum(x is not None for x in (replay, draft_from, revise_from)) > 1
                or (not draft_from and (requirement or function))
            ):
                raise ValueError("Use one mode only")
            if replay:
                data, path = run_runtime(root, replay)
                typer.echo(json.dumps(data, ensure_ascii=False))
                typer.echo(str(path))
                raise typer.Exit({"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[data["gate"]])
            path = (
                revise(root, revise_from)
                if revise_from
                else draft(root, draft_from, requirement, function)
                if draft_from
                else save(root, source, test, include or [], limit, line)
            )
            typer.echo(path.read_text(encoding="utf8"))
            typer.echo(str(path))
            typer.echo(
                "仅限可信项目。副本不提供安全沙箱。请核对断言、文件及变异位置，运行即批准本次计划。"
            )
            typer.echo(f'testos mutate "{root}" --run {path.parent.name}')
        except (
            ValueError,
            KeyError,
            TypeError,
            SyntaxError,
            OSError,
            httpx.HTTPError,
            RecursionError,
        ) as exc:
            typer.echo(f"INCONCLUSIVE · {exc}", err=True)
            raise typer.Exit(2) from exc
