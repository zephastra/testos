"""Human-approved discovery, independent supplements and one-shot repair monitoring."""

import hashlib
import json
import re
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer

from . import desk_ai, project_suite, runtime_review
from .accept import ask_model
from .agent_commands import agents
from .agent_hook import configure
from .local_check import repository
from .project_center import inspect
from .project_scan import scan
from .watch_repair import follow

Row = dict[str, Any]
Folder = Annotated[Path, typer.Argument()]


def relevance(text: str, tests: list[str]) -> tuple[bool, int, bool]:
    """Prioritize explicit obligations with test vocabulary, never claim coverage."""
    words = set(re.findall(r"[a-z]{4,}|[\u4e00-\u9fff]{2,}", text.lower()))
    terms = set(re.findall(r"[a-z]{4,}", " ".join(Path(t).stem for t in tests).lower()))
    return (
        bool(re.search(r"\b(must|shall|never|should)\b|必须|禁止|不得", text, re.I)),
        len(words & terms),
        len(words) > 3,
    )


def matches(data: Row) -> list[Row]:
    """Rank recorded evidence; never manufacture an acceptance criterion."""
    pairs = []
    for target in desk_ai.candidates(data):
        tokens = set(re.findall(r"[a-zA-Z]{3,}", target["function"].lower()))
        for rule in data["rules"]:
            if not 1 <= len(rule["text"]) <= 1000:
                continue
            numbers = set(re.findall(r"(?<![\d.])-?\d+(?![\d.])", rule["text"]))
            words = set(re.findall(r"[a-zA-Z]{3,}", rule["text"].lower()))
            overlap = sorted(tokens & words)
            hits = [v for v in target["probes"] if str(v) in numbers]
            if overlap or hits:
                pairs.append(dict(target=target, rule=rule, words=overlap, inputs=hits))
    return sorted(
        pairs,
        key=lambda p: (bool(p["words"] and p["inputs"]), len(p["words"]), len(p["inputs"])),
        reverse=True,
    )


def imported_cases(path: Path) -> Row:
    """Import data-only Agent replies for the same evidence and assertion review."""
    with path.open("rb") as source:
        raw = source.read(64001)
    if len(raw) > 64000:
        raise ValueError("Reply exceeds 64 KB")
    rows = json.loads(raw)["cases"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 20:
        raise ValueError("Expected 1–20 cases")
    cases = []
    for row in rows:
        if not isinstance(row["basis"], str) or type(row["expected"]) is not bool:
            raise ValueError("Expected a source quote and boolean result")
        cases.append(
            dict(
                check=json.dumps(row["args"]),
                expected=json.dumps(row["expected"]),
                basis=row["basis"],
            )
        )
    return dict(digest=hashlib.sha256(raw).hexdigest(), result=dict(cases=cases))


def register_flow(app: typer.Typer) -> None:
    @app.command("discover-tests")
    def discover_tests(
        folder: Folder = Path("."), choice: int = 0, cases: Path | None = None
    ) -> None:
        """Review ranked rule/gap pairs before sharing a requirement or running project code."""
        try:
            root = folder.resolve(strict=True)
            data = scan(root)
            options = matches(data)
            typer.echo(
                f"Rules {len(data['rules'])} · test files {len(data['tests'])}"
                f" · matches {len(options)}"
            )
            if not options:
                if not data["rules"] or cases:
                    raise ValueError("没有可执行的整数匹配，未执行项目。请核对需求与参数。")
                from .project_commands import plan_rule

                typer.echo("暂无可执行的整数匹配。可根据原文生成待审用例，不会执行或判定通过。")
                candidates = sorted(
                    enumerate(data["rules"], 1),
                    key=lambda pair: relevance(pair[1]["text"], data["tests"]),
                    reverse=True,
                )
                for number, item in candidates[:20]:
                    typer.echo(f"{number} · {item['source']}:{item['line']} · {item['text']}")
                if not choice:
                    choice = typer.prompt("选择需求编号，0 退出", type=int, default=0)
                if choice == 0:
                    raise typer.Exit(2)
                if choice not in {i for i, _ in candidates[:20]}:
                    raise ValueError("请选择已展示的需求")
                current = inspect(root)
                if current["snapshot"] != data["snapshot"] or current["rules"] != data["rules"]:
                    raise ValueError("项目已变化，请重新扫描")
                typer.confirm("确认基于所选原文生成待审核草稿？", abort=True)
                draft = plan_rule(current, choice)
                typer.echo(draft.read_text(encoding="utf8"))
                typer.echo(f"UNCONFIRMED · {draft}")
                raise typer.Exit(2)
            for i, pair in enumerate(options[:20], 1):
                target, rule = pair["target"], pair["rule"]
                typer.echo(
                    f"{i} {target['source']} / {target['function']}"
                    f" · {rule['source']}:{rule['line']} · {rule['text']}"
                )
            if not choice:
                choice = typer.prompt("Candidate number", type=int, default=1)
            if not 1 <= choice <= min(20, len(options)):
                raise ValueError("Unknown choice")
            selected = options[choice - 1]
            target, rule = selected["target"], selected["rule"]
            typer.echo(json.dumps(selected, ensure_ascii=False, indent=2))
            typer.confirm("Confirm this source governs the selected function?", abort=True)
            center = inspect(root)
            if center["snapshot"] != data["snapshot"]:
                raise ValueError("Project changed")
            if cases is None:
                response = ask_model(rule["text"], operators=[target["operator"]])
            else:
                response = imported_cases(cases)
            path, code = desk_ai.prepare(root, center, target, rule["text"], response)
            typer.echo(code)
            typer.echo(f"Draft {path}")
            typer.echo(json.dumps(json.loads(path.read_text(encoding="utf8"))["files"], indent=2))
            if not typer.confirm(
                "Approve these assertions and run trusted code with local user permissions?"
            ):
                return
            report, evidence = runtime_review.run_runtime(root, path.parent.name)
            typer.echo(f"{report['gate']} · {evidence}")
            raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(report["gate"], 2))
        except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
            typer.echo(f"INCONCLUSIVE · {exc}", err=True)
            raise typer.Exit(2) from exc

    @app.command("agent-loop")
    def agent_loop(folder: Folder = Path("."), agent: str = "both", seconds: int = 120) -> None:
        """Arm Stop feedback and one approved replay. Requires a trusted Git checkout."""
        try:
            root = repository(folder)
            if not 1 <= seconds <= 600:
                raise ValueError("Use 1–600 seconds")
            key = inspect(root)["suite"]["id"]
            plan = project_suite.checked_suite(root, key)
            clients = agents(agent)
            preview = configure(root, clients, None, None, False, True, key)
            typer.echo(
                json.dumps(
                    {"hooks": preview["configs"], "plan": plan}, indent=2, ensure_ascii=False
                )
            )
            typer.confirm("Run this trusted scope twice with your account permissions?", abort=True)
            report, original = project_suite.execute(root, key)
            typer.echo(f"{report['gate']} · {original}")
            if report["gate"] != "BLOCK" or report["changed"]:
                raise typer.Exit(0 if report["gate"] == "PASS" else 2)
            typer.confirm(
                f"Install persistent hooks and permit one replay within {seconds}s?",
                abort=True,
            )
            configure(root, clients, None, None, True, True, key)
            typer.echo(
                "Hooks remain installed until testos disconnect. Start a trusted client session."
            )
            result, revision = follow(root, key, seconds)
            typer.echo(
                json.dumps(dict(original=str(original), replay=str(revision), gate=result["gate"]))
            )
            raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            typer.echo(f"INCONCLUSIVE · {exc}", err=True)
            raise typer.Exit(2) from exc
