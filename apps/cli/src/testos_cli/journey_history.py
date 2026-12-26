"""Observational comparisons only. Compare identical approved criteria, never infer a rule."""

from typing import Any

from .project_scan import fingerprint

Row = dict[str, Any]


def criteria(record: Row) -> str:
    return fingerprint({key: record[key] for key in ("format", "project", "spec", "order", "pins")})


def projection(row: Row) -> Row:
    delivery = row.get("correlation", {})
    result: Row = {
        k: row[k] for k in ("status", "reason", "tables", "files", "observer") if k in row
    }
    result["http"] = row.get("calls", [])
    if delivery:
        result["delivery"] = {
            k: delivery[k]
            for k in (
                "closed",
                "response_row_matched",
                "late",
                "duplicates",
                "missing",
                "unexpected",
                "failed",
                "cache_matched",
            )
            if k in delivery
        }
    return result


def compare(before: Row, after: Row) -> Row:
    if before["rules"] != after["rules"]:
        raise ValueError("Incomparable checks")
    changes = []
    newly_observed: list[int] = []
    not_rechecked: list[int] = []
    times = []
    for left, right in zip(before["steps"], after["steps"], strict=True):
        if left["step"] != right["step"]:
            raise ValueError("Unmatched steps")
        i = left["step"]
        if left["status"] == "NOT_RUN" or right["status"] == "NOT_RUN":
            if left["status"] != right["status"]:
                (newly_observed if left["status"] == "NOT_RUN" else not_rechecked).append(i)
            continue
        a, b = projection(left), projection(right)
        changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        if changed:
            changes.append(
                dict(step=i, fields=changed, previous=left["status"], current=right["status"])
            )
        timing: Row = {}
        if "http_ms" in left and "http_ms" in right:
            timing["http_ms"] = right["http_ms"] - left["http_ms"]
        prior, current = left.get("correlation", {}), right.get("correlation", {})
        if "first_seen_ms" in prior and "first_seen_ms" in current:
            timing["first_seen_ms"] = current["first_seen_ms"] - prior["first_seen_ms"]
        if timing:
            times.append(dict(step=i, **timing))
    return dict(
        baseline=before["receipt"],
        previous_gate=before["gate"],
        current_gate=after["gate"],
        implementation_changed=(before["revision"] != after["revision"])
        if before["revision"] and after["revision"]
        else None,
        recovery_changed=before["recovery"] != after["recovery"],
        changes=changes,
        newly_observed=newly_observed,
        not_rechecked=not_rechecked,
        timing_delta=times,
        evaluation="OBSERVATION_ONLY",
    )


def point(record: Row, report: Row) -> Row:
    stage = report["stages"][0]
    paths = record["subject"].get("journey")
    return dict(
        receipt=report["receipt"],
        gate=report["gate"],
        rules=criteria(record),
        revision=fingerprint(paths) if paths else None,
        recovery=stage["recovery"],
        steps=stage["steps"],
    )
