"""Local workflow bindings for reviewed, model-directed browser cases."""

import re
from pathlib import Path
from typing import Any

from . import browser_case, browser_directed
from .project_scan import fingerprint

Row = dict[str, Any]


def summary(root: Path, rid: str, sha: str) -> Row:
    report = browser_case.read_case(root, rid + ":" + sha)
    scope = report["scope"]
    if scope["mode"] != "run" or "assisted" not in scope:
        raise ValueError("Expected a model-directed browser result")
    events = report["evidence"]
    result = report["result"]
    checks = result["checks"]
    lifecycle = []
    for op in browser_directed.samples(scope):
        statuses = {v for k, v in checks.items() if k.startswith(op + ".")}
        business = (
            "NOT_RUN"
            if not statuses
            else "BLOCK"
            if "BLOCK" in statuses
            else "PASS"
            if statuses == {"PASS"}
            else "INCONCLUSIVE"
        )
        lifecycle.append(dict(operation=op, business=business))
    return dict(
        id=rid,
        plan=rid + "." + fingerprint(dict(id=rid, scope=scope)),
        gate=result["gate"],
        release=result["release"],
        decisions=len(events["decisions"]),
        lifecycle=lifecycle,
        recovery=events["recovery"],
        gaps=len(events["gaps"]),
        discrepancies=[k for k, v in checks.items() if v == "BLOCK"],
        stops=[e["category"] for e in events["decisions"] if e["decision"] == "stop"],
    )


def dispatch(root: Path, req: Row, model: Row | None) -> Row:
    action = req["action"]
    approved = req.get("approved", "")
    if req.get("url") or req.get("quick"):
        raise ValueError("Expected an isolated text plan")
    if action == "text_sources":
        index = browser_case.history(root)
        return dict(
            items=[
                dict(ref=row["ref"], time=row["time"])
                for row in index["items"]
                if row["kind"] == "survey"
                and row["status"] == "READY"
                and not row.get("repair_for")
            ],
            invalid=index["invalid"],
        )
    if action == "open":
        plan = browser_directed.opened(root, req["ref"])
        source = plan["request"]["source"]
        item = browser_case.read_case_source(root, source)
        scope = browser_directed.bind(browser_case.run_scope(item, source, ""), plan)
        return dict(plan=plan, fixture=scope["fixture"]["id"])
    if not model:
        raise ValueError("Select a default model")
    if action == "text_propose":
        return browser_directed.propose(root, req["source"], req["goal"], model, approved)
    if not (
        (action == "verify_preview" and approved == "")
        or (action == "verify_run" and re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", approved))
    ):
        raise ValueError("Review the exact text plan before submitting")
    item = browser_case.assisted_run(root, req["ref"], model, approved)
    if not approved:
        scope = item["scope"]
        return dict(
            digest=item["approve"],
            scope=scope,
            fixture=scope["fixture"]["id"],
            version="Chromium " + scope["browser"]["version"],
            model=item["model"],
            destination=item["destination"],
            max_calls=item["max_calls"],
        )
    sha = item["ref"].split(":")[1]
    result = summary(root, item["id"], sha)
    if result["plan"] != approved:
        raise ValueError("Browser receipt mismatch")
    return dict(kind="browser", digest=approved, sha=sha, result=result)
