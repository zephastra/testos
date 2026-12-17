"""Detached UI jobs and local desktop suites. Never run code from a shared queue."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

from .ui_client import archived, dispatch

Row = dict[str, Any]


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def normalize(root: Path, steps: list[Row], project: Path | None = None) -> list[Row]:
    if not 1 <= len(steps) <= 23:
        raise ValueError("Invalid step count")
    plan = []
    for i, step in enumerate(steps):
        after = step["after"]
        if (
            not isinstance(after, list)
            or any(type(k) is not int or not 0 <= k < i for k in after)
            or len(set(after)) != len(after)
        ):
            raise ValueError("Invalid dependency or display option")
        if set(step) == {"suite", "after"} and project is not None:
            from .project_suite import checked_suite

            checked_suite(project, step["suite"])
            plan.append(dict(step=step, approved=step["suite"]))
            continue
        if (
            set(step) - {"assets"} != {"url", "dark", "mobile", "after"}
            or not isinstance(step["url"], str)
            or not isinstance(step.get("assets", []), list)
            or any(type(step[k]) is not bool for k in ("mobile", "dark"))
        ):
            raise ValueError("Invalid UI step or desktop suite required")
        preview = dispatch(root, dict(step, action="preview", pixels=True))
        plan.append(dict(step=step, approved=preview["digest"]))
    return plan


def publish(folder: Path, index: int, state: Row) -> None:
    # Publish an immutable complete event only if nobody won this transition.
    tmp = folder / (uuid4().hex + ".tmp")
    with tmp.open("x", encoding="utf8") as stream:
        json.dump(state, stream)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(tmp, folder / f"{index}.json")
    finally:
        tmp.unlink()


def latest(folder: Path) -> tuple[int, Row]:
    i = 0
    while (folder / f"{i + 1}.json").exists():
        i += 1
    return i, json.loads((folder / f"{i}.json").read_bytes())


def launch(folder: Path, owner: str, project: Path | None = None) -> None:
    args = [sys.executable, "-I", "-B"]
    modules = Path(__file__).resolve().parents[1]
    if (modules / "browsers").is_dir():
        args.append("-S")
    args.extend(
        [
            "-c",
            "import sys;sys.path.insert(0,sys.argv[1]);"
            "from testos_cli.flow_worker import work;from pathlib import Path;"
            "work(Path(sys.argv[2]),sys.argv[3],Path(sys.argv[4]) if sys.argv[4] else None)",
            str(modules),
            str(folder),
            owner,
            str(project) if project else "",
        ]
    )
    subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=os.name != "nt",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def control(root: Path, req: Row, *, desktop: bool = False) -> Row:
    base = Path(os.getenv("TESTOS_FLOW_HOME", str(root / "background"))).resolve()
    action = req["action"]
    key = uuid4().hex if action == "job_submit" else req["key"]
    if action == "job_submit" and any("suite" in s for s in req["steps"]):
        key = "local-" + key
    project = None
    if key.startswith("local-"):
        if not desktop or not req.get("project") or not Path(req["project"]).is_absolute():
            raise ValueError("Open the original trusted project on this desktop")
        project = Path(req["project"]).resolve(strict=True)
        base = root / "local-jobs" / digest(str(project))[:16]
    if not re.fullmatch("(?:local-)?[0-9a-f]{32}", key):
        raise ValueError("Invalid receipt")
    folder = base / digest(key)
    if action == "job_submit":
        plan = normalize(root, req["steps"], project)
        folder.mkdir(parents=True)
        publish(
            folder,
            0,
            dict(
                plan=plan, fingerprint=digest(plan), results=[], owner=uuid4().hex, status="READY"
            ),
        )
    i, state = latest(folder)
    if digest(state["plan"]) != state["fingerprint"]:
        raise ValueError("Changed workflow")
    if action == "job_report":
        item = next(r for r in state["results"] if r.get("ticket") == req["ticket"])
        if item.get("suite") and project:
            return suite_report(project, item)
        data = archived(folder / "reports", item["ticket"], item["sha"], for_retest=True)
        report = data["report"]
        return dict(
            status=report["status"],
            findings=report["findings"],
            gaps=report["gaps"],
            coverage=report["coverage"],
            run_id=item["ticket"],
        )
    if action in ("job_pause", "job_resume", "job_abandon"):
        if req["revision"] != i or req["fingerprint"] != state["fingerprint"]:
            raise ValueError("Refresh before changing ownership")
        if action == "job_pause" and state["status"] in ("READY", "RUNNING"):
            state["status"] = "PAUSED" if state["status"] == "READY" else "PAUSING"
        elif action == "job_abandon" and state["status"] == "PAUSING":
            state["results"].append(dict(ticket=state.pop("ticket"), status="INCOMPLETE"))
            state.update(
                owner=uuid4().hex,
                status=("PAUSED" if len(state["results"]) < len(state["plan"]) else "REVIEW"),
            )
        elif action == "job_resume" and state["status"] == "PAUSED":
            if normalize(root, req["steps"], project) != state["plan"]:
                raise ValueError("Different plan or driver rules")
            for idx, result in enumerate(state["results"]):
                if result["status"] == "PASS":
                    if (
                        not project
                        or result["suite"] != state["plan"][idx]["approved"]
                        or suite_report(project, result)["gate"] != "PASS"
                    ):
                        raise ValueError("Invalid project evidence")
                if result["status"] == "OBSERVED":
                    old = archived(
                        folder / "reports", result["ticket"], result["sha"], for_retest=True
                    )["report"]
                    if (
                        old["status"] != "OBSERVED"
                        or old["plan_hash"] != state["plan"][idx]["approved"]
                    ):
                        raise ValueError("Previous evidence unavailable")
            state.update(status="READY", owner=uuid4().hex)
        else:
            raise ValueError("Cannot change ownership")
        publish(folder, i + 1, state)
    if action in ("job_submit", "job_resume"):
        try:
            if project:
                launch(folder, state["owner"], project)
            else:
                launch(folder, state["owner"])
        except OSError:
            # A READY job can be paused and reclaimed without repeating a node.
            pass
    i, state = latest(folder)
    return dict(
        key=key,
        location=folder.name,
        revision=i,
        status=state["status"],
        results=state["results"],
        fingerprint=state["fingerprint"],
        total=len(state["plan"]),
        steps=[n["step"] for n in state["plan"]],
    )


def suite_report(project: Path, item: Row) -> Row:
    from .project_history import home
    from .project_suite import checked_suite

    checked_suite(project, item["suite"])
    if not re.fullmatch(r"run-[0-9a-f]{32}\.json", item["report"]):
        raise ValueError("Invalid report identifier")
    path = home(project) / "suites" / item["suite"] / item["report"]
    raw = path.read_bytes()
    data = json.loads(raw)
    if (
        hashlib.sha256(raw).hexdigest() != item["sha"]
        or data["plan"] != item["suite"]
        or data["gate"] != item["status"]
    ):
        raise ValueError("Changed project evidence")
    summary = {k: data[k] for k in ("report", "gate", "counts", "gaps")}
    summary["cases"] = [
        dict(
            test=c["test"],
            status=c["status"],
            unstable=c["unstable"],
            runs=[{k: r[k] for k in ("status", "tests", "reason") if k in r} for r in c["runs"]],
        )
        for c in data["cases"]
    ]
    return summary


def work(folder: Path, owner: str, project: Path | None = None) -> None:
    while True:
        i, state = latest(folder)
        if state["owner"] != owner or state["status"] != "READY":
            return
        if digest(state["plan"]) != state["fingerprint"]:
            return
        results = state["results"]
        n = state["plan"][len(results)]
        ticket = uuid4().hex
        try:
            publish(folder, i + 1, dict(state, status="RUNNING", ticket=ticket))
        except FileExistsError:
            return
        result: Row = {"status": "SKIPPED"}
        ready = all(results[k]["status"] in ("OBSERVED", "PASS") for k in n["step"]["after"])
        if ready and "suite" in n["step"]:
            try:
                from .project_suite import execute

                if project is None or n["step"]["suite"] != n["approved"]:
                    raise ValueError("Desktop approval required")
                report, path = execute(project, n["approved"])
                result = dict(
                    status=report["gate"],
                    ticket=ticket,
                    report=path.name,
                    suite=n["approved"],
                    sha=hashlib.sha256(path.read_bytes()).hexdigest(),
                )
                suite_report(project, result)
            except Exception:
                result = dict(status="INCOMPLETE", ticket=ticket)
        elif ready:
            try:
                out = dispatch(
                    folder / "reports",
                    dict(
                        n["step"], action="run", pixels=True, ticket=ticket, approved=n["approved"]
                    ),
                )
                result = dict(status=out["report"]["status"], ticket=ticket, sha=out["sha"])
            except Exception:
                result = dict(status="INCOMPLETE", ticket=ticket)
        while True:
            j, current = latest(folder)
            if current["owner"] != owner or current.get("ticket") != ticket:
                return
            updated = [*results, result]
            status = "PAUSED" if current["status"] == "PAUSING" else "READY"
            if len(updated) == len(state["plan"]):
                status = (
                    "FINISHED"
                    if all(r["status"] in ("OBSERVED", "PASS") for r in updated)
                    else "REVIEW"
                )
            try:
                publish(folder, j + 1, dict(state, status=status, results=updated))
                break
            except FileExistsError:
                continue
