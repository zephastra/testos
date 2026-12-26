"""Local repair hints derived from matching receipts; never transmit filenames or source."""

import ast
import json
from pathlib import Path
from typing import Any

import typer

from . import agent_kit, agent_memory, agent_plan, connection
from .local_retest import read
from .project_scan import fingerprint, scan
from .project_scope import hashes

Row = dict[str, Any]


def positions(
    data: Row, suite: Row, *, local: bool = False, files: dict[str, bytes] | None = None
) -> list[Row]:
    cases = {c["test"]: c for c in suite["cases"]}
    order = sorted(cases)
    tests = sorted(suite["test_hashes"])
    out = []
    for index, item in enumerate(data["cases"], 1):
        if item["status"] != "BLOCK":
            continue
        test = item["test"]
        entry = cases[test]
        runs = item["runs"]
        refs = sorted(set(entry["files"]) - set(tests))
        seen = [
            {e[1] for e in run.get("observed", {}).get("edges", []) if e[1] in refs}
            | (set(run.get("observed", {}).get("loaded", [])) & set(refs))
            for run in runs
        ]
        common = set.intersection(*seen) if seen else set()
        detail: Row = dict(
            case=index,
            plan_case=order.index(test) + 1,
            test_indices=[tests.index(t) + 1 for t in entry.get("tests", [test])],
            repeated_assertion=len(runs) == 2 and all(r["status"] == "ASSERTION" for r in runs),
            failed_assertions=len(runs[0].get("failed", [])),
            dependencies=len(refs),
            observed_indices=[i for i, p in enumerate(refs, 1) if p in common],
        )
        if local:
            detail.update(test=test, dependency_files=refs, observed_in_both=sorted(common))
            if files and test in files and test.endswith(".py"):
                failed = runs[0].get("failed", [])
                tree = ast.parse(files[test])
                detail["test_definition_lines"] = [
                    fn.lineno
                    for fn in tree.body
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and fingerprint(test + "::" + fn.name)[:12] in failed
                ]
        out.append(detail)
    return out


def evidence(link: connection.Connection, receipt: str = "") -> Row:
    if receipt:
        if len(receipt) != 64:
            raise ValueError("Invalid receipt")
        session = None
        for folder in link.root.iterdir():
            if len(folder.name) != 64:
                continue
            try:
                candidate, report, _ = agent_memory.load_entry(link, folder)
            except agent_kit.ERRORS:
                continue
            if report.get("receipt") == receipt:
                session = candidate
                break
    else:
        session = link.active()
    if session is None:
        raise ValueError("Missing receipt")
    report = session.result()
    if report.get("gate") != "BLOCK" or (receipt and report["receipt"] != receipt):
        raise ValueError("Select a verified failure")
    output: Row = dict(
        receipt=report["receipt"],
        diagnosis=connection.explain(report),
        next_step="Inspect the implementation. Preserve assertions and request a separate recheck.",
    )
    memory, _ = agent_memory.review(link)
    entry = next((x for x in memory["runs"] if x["receipt"] == report["receipt"]), None)
    if entry:
        output["related"] = [
            dict(receipt=x["receipt"], gate=x["gate"], parent=x["parent"])
            for x in memory["runs"]
            if x["receipt"] != entry["receipt"] and x["rules"] == entry["rules"]
        ][-8:]
    if "files" in report:
        raw = read(session.folder / "receipt.json")
        if fingerprint(raw) != report["receipt"]:
            raise ValueError("Changed state evidence")
        output["snapshots"] = [
            {k: facts[k] for k in ("files", "file_details", "omitted_file_details") if k in facts}
            for facts in (raw["facts"], raw["facts"].get("replay", {}))
            if "files" in facts
        ]
    if session.ticket["format"] == "agent-plan/10":
        record = agent_plan.verified(session.folder, report["receipt"])
        stored = record["spec"]
        basis = stored["journey"]
        position = output["diagnosis"]["step"]
        failed = report["stages"][0]["steps"][position - 1]
        expected = stored["sequence"]["steps"][position - 1]
        output.update(
            citation={k: basis[k] for k in ("document", "line", "quote")},
            failure_step=position,
            method=expected["method"],
            path=expected["check"]["path"],
            expected_response=expected["check"]["expect"],
            expected_effects=expected["effects"],
            differences=failed.get("tables", []),
            calls=failed.get("calls", []),
            observer=failed.get("observer"),
            correlation=failed.get("correlation"),
            action=failed.get("action"),
            behavior=entry.get("behavior") if entry else None,
            recovery=report["stages"][0]["recovery"],
            unrun_steps=[
                r["step"] for r in report["stages"][0]["steps"] if r["status"] == "NOT_RUN"
            ],
        )
    if "contract" in session.ticket.get("methods", []):
        record = agent_plan.verified(session.folder, report["receipt"])
        rule = record["spec"]["contract"]
        data = agent_plan.observed(
            link.bound_project(),
            session.folder,
            "contract",
            agent_plan.Plan.model_validate(record["spec"]),
            record,
            read(session.folder / "receipt.json")["sources"]["contract"],
        )
        output.update(
            citation={k: rule[k] for k in ("document", "line", "quote")},
            original=record["subject"]["contract"],
        )
        if "rows" in data:
            failed = [
                dict(case=i, **r)
                for i, r in enumerate(data["rows"], 1)
                if r["result"] == "MISMATCH"
            ]
            output.update(
                target=record["pins"]["contract"]["target"],
                failures=failed,
                smallest_observed=min(failed, key=lambda r: len(json.dumps(r["input"]))),
            )
        else:
            output["observation"] = data
    if "examples" in session.ticket.get("methods", []):
        record = agent_plan.verified(session.folder, report["receipt"])
        spec = record["spec"]["examples"]
        raw = read(session.folder / "examples.json")
        if fingerprint(raw) != read(session.folder / "receipt.json")["sources"]["examples"]["sha"]:
            raise ValueError("Changed example evidence")
        output.update(
            source=spec["source"],
            function=spec["function"],
            basis=spec["basis"],
            original=record["subject"]["examples"],
            failures=[
                dict(case=i, **row)
                for i, row in enumerate(raw["rows"], 1)
                if row["result"] != "MATCH"
            ],
        )
    if "project" in session.ticket.get("methods", []):
        record = agent_plan.verified(session.folder, report["receipt"])
        raw = read(session.folder / "receipt.json")
        plan = agent_plan.Plan.model_validate(record["spec"])
        data = agent_plan.observed(
            link.bound_project(), session.folder, "project", plan, record, raw["sources"]["project"]
        )
        if data["gate"] != "BLOCK":
            return output
        files: dict[str, bytes] = {}
        scan(link.project, inventory=files)
        now = hashes(files)
        suite = record["pins"]["project"]["suite"]
        unchanged = {p: files[p] for p, h in suite["test_hashes"].items() if now.get(p) == h}
        output["failures"] = positions(data, suite, local=True, files=unchanged)
        old = record["subject"].get("file_hashes", {})
        if old:
            output["changed_since_failure"] = sorted(
                p for p in old.keys() | now.keys() if old.get(p) != now.get(p)
            )
    return output


def repair_context(
    connection_path: Path | None = typer.Option(None, "--connection"),
    receipt: str = "",
    project: Path | None = None,
) -> None:
    """Local-only verified failure, test definition lines and observed dependencies."""
    try:
        typer.echo(
            json.dumps(
                evidence(connection.selected(connection_path, project), receipt), ensure_ascii=False
            )
        )
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter("Select an intact BLOCK receipt from this connection.") from exc
