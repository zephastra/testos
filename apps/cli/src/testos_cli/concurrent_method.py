from __future__ import annotations

from ssl import SSLContext
from typing import TYPE_CHECKING, Any

from . import api_flow, state_check

if TYPE_CHECKING:
    from .managed_sequence import Action, Sequence

from contextlib import ExitStack

import httpx

from . import local_api
from .project_scan import fingerprint

Row = dict[str, Any]


def attempt(
    flow: Sequence, step: Action, path: str, prior: Row, row: Row, *, context: SSLContext
) -> tuple[Row, bool]:
    results: list[Row] = [{} for _ in range(step.workers)]
    calls: list[Row] = [{} for _ in results]
    row["calls"] = calls
    with ExitStack() as stack:
        clients = [
            stack.enter_context(
                httpx.Client(
                    verify=context,
                    trust_env=False,
                    follow_redirects=False,
                    timeout=3,
                    headers={"Accept-Encoding": "identity", "Accept": "application/json"},
                )
            )
            for _ in results
        ]

        def invoke(i: int) -> None:
            results[i] = api_flow.request(clients[i], flow.origin, path, step, calls[i])

        if step.workers == 1:
            invoke(0)
        else:
            events = state_check.measure_batch(step.workers, invoke)
            subject = fingerprint(calls)
            row["intervals"] = [event.model_dump() for event in events]
            row["batch"] = state_check.overlap(
                state_check.Batch(runs=events, snapshot=subject), step.workers, subject
            )
            if row["batch"]["completed"] != step.workers:
                row["reason"] = "request_uncertain"
                return {}, True
    accepted = []
    conflicts = 0
    for call, response in zip(calls, results, strict=True):
        if call["http_status"] == 409 and step.conflicts:
            conflicts += 1
            call.pop("reason", None)
            call["status"] = "CONFLICT"
        elif call["http_status"] != step.check.status:
            row["reason"] = "http_status"
        elif local_api.mismatches(step.check, response, prior):
            call["status"] = "BLOCK"
            row["reason"] = "response"
        else:
            call["status"] = "PASS"
            accepted.append(response)
    if conflicts != step.conflicts:
        row["reason"] = "conflict_count"
    if row.get("reason"):
        row["status"] = "BLOCK"
        return {}, False
    # Data dependencies may consume only values shared by every successful worker.
    common = {
        k: v
        for k, v in accepted[0].items()
        if type(v) in (int, str, bool)
        and all(type(r.get(k)) is type(v) and r[k] == v for r in accepted[1:])
    }
    return common, False
