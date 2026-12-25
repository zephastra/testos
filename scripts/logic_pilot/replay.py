"""Replay all supplements with the real mutation runner, independently of holdout scoring."""

import argparse
import os
import time
from pathlib import Path

from corpus import PROTOCOL, TASKS
from measure import rows, verify_response
from session import digest, read, write
from testos_cli import runtime_review as review


def matches(details, closed, arm):
    return (
        set(details) == set(TASKS)
        and arm["verified"]
        and closed == sorted(arm["closed_gaps"])
        and all(
            "closed" in row
            and row["gate"] in {"PASS", "INCONCLUSIVE"}
            and not row["counts"]["INCONCLUSIVE"]
            for row in details.values()
        )
    )


def replay(out):
    os.environ["TESTOS_PROJECT_HOME"] = str(out / "mutations")
    frozen = read(out / "freeze.json")
    summary = read(out / "summary.json")
    if summary["status"] != "VERIFIED":
        raise ValueError("Need verified sealed test results")
    target = out / "supplement-check"
    target.mkdir()
    failed = []
    for arm in PROTOCOL["arms"]:
        answers = verify_response(out, arm)
        details = {}
        start = time.monotonic()
        for k, old in frozen["plans"].items():
            if "plan" not in old:
                details[k] = {"gate": "NOT_RUN"}
                continue
            project = out / "developer-projects" / k
            old_plan, _ = review.load(project, old["plan"])
            original = read(out / old["report"])
            if digest(original) != old["sha"] or original["gate"] not in {"PASS", "INCONCLUSIVE"}:
                raise ValueError("Baseline changed or blocked")
            supplement = {
                "function": "check",
                "requirement": TASKS[k][0],
                "examples": [{"args": r[:3], "expected": r[3]} for r in rows(answers[k], 4)],
                "origin": old["plan"],
                "report": original["report"],
                "status": "DRAFT",
            }
            key = review.save(
                project, "sample.py", "test_sample.py", [], 20, extra=supplement, parent=old["plan"]
            ).parent.name
            plan, _ = review.load(project, key)
            if plan["sites"] != old_plan["sites"] or plan["files"] != old_plan["files"]:
                raise ValueError("Changed replay scope")
            result, path = review.run_runtime(project, key)
            details[k] = {
                "gate": result["gate"],
                "counts": result["counts"],
                "sha": digest(result),
                "report": path.relative_to(out).as_posix(),
                "plan": key,
            }
            if result["baseline"]["status"] != "PASS" or result["control"] != result["baseline"]:
                details[k]["status"] = "INVALID_BASELINE"
            else:
                prior = {r["offset"]: r["outcome"] for r in original["cases"]}
                details[k]["closed"] = [
                    f"{k}.{r['offset']}"
                    for r in result["cases"]
                    if r["outcome"] == "DETECTED" and prior[r["offset"]] == "SURVIVED"
                ]
            if read(out / old["report"]) != original:
                raise ValueError("Lost original failure")
        closed = sorted(c for v in details.values() for c in v.get("closed", []))
        ok = matches(details, closed, summary["arms"][arm])
        if not ok:
            failed.append(arm)
        write(
            target / f"{arm}.json",
            {
                "details": details,
                "closed": closed,
                "matches": ok,
                "seconds": round(time.monotonic() - start, 3),
            },
        )
        print(arm, ok, closed, flush=True)
    if failed:
        raise RuntimeError("Supplement replay mismatch: " + ", ".join(failed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    replay(parser.parse_args().directory.resolve(strict=True))
