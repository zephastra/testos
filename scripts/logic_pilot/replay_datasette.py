"""Audit a completed, local Datasette pilot offline. No model, server or browser needed."""

import argparse
import json
import os
from pathlib import Path

from check_datasette import read
from service_policy import policies, review_client
from testos_cli.load_history import read_measurement
from testos_cli.local_fixture import Fixture
from testos_cli.local_verification import summary
from testos_cli.project_history import home
from testos_cli.project_scan import fingerprint


def require(condition, message):
    if not condition:
        raise ValueError(message)


def traffic_check(rows, deltas, requests):
    """Verify the read sequence from independent service-side observations."""
    events = [0, 1] + [2] * requests
    require(len(rows) == len(events), "Unexpected read count")
    changes = []
    for index, (row, event) in enumerate(zip(rows, events, strict=True)):
        attempt = max(index - 2, 0)
        require(attempt < 8, "Read outside the finite experiment")
        delta = deltas[event][attempt]
        require(
            (row["event"], row["attempt"], row["delta"]) == (event, attempt, delta),
            "Wrong injection or request order",
        )
        changes.append(delta)
    return [5, 5, 5 + sum(changes[:2]), 5 + sum(changes)]


def replay(folder, policy):
    os.environ["TESTOS_PROJECT_HOME"] = str(folder / "evidence")
    root = folder / "project"
    run = read(folder / "run.json")
    preview = read(folder / "preview.json")
    cases = policies(policy)
    require(cases == read(folder / "cases.json"), "Changed policy")
    scope = preview["scope"]
    require(run["plan"] == preview["digest"] == fingerprint(scope), "Changed preview")
    require(not run["smoke"] and len(run["records"]) == len(cases["variants"]) * 3, "Partial trial")
    server = read(folder / "port.json")
    require(
        isinstance(server, dict) and server["pid"] == scope["plan"]["observe_pid"],
        "Missing server process identity",
    )
    fixture = Fixture(root, scope["fixture"]["id"])
    require(
        fixture.binding == scope["fixture"]
        and fixture.matches()
        and not fixture.pending.exists()
        and fixture.seed.read_bytes() == (folder / "source.sqlite").read_bytes(),
        "Check recovery",
    )
    traffic = [
        json.loads(s) for s in (folder / "traffic.jsonl").read_text(encoding="utf8").splitlines()
    ]
    seen = set()
    cursor = 0
    results = {}
    for index, row in enumerate(run["records"]):
        name = list(cases["variants"])[index // 3]
        variant = cases["variants"][name]
        require(
            row == read(folder / f"trial-{index + 1:02d}.json")
            and row["restored"] is True
            and (row["id"], row["name"], row["repeat"]) == (index + 1, name, index % 3 + 1),
            "Wrong trial or order",
        )
        rid = row["report"]["id"]
        verified = summary(root, rid, row["sha"])
        require(
            verified == row["report"] and verified["plan"] == run["plan"] and rid not in seen,
            "Unexpected or duplicate record",
        )
        seen.add(rid)
        report = read(home(root) / "verification" / rid / "report.json")
        samples = report["observations"]
        require(
            [s["stage"] for s in samples] == ["initial", "after_ui", "after_api", "final"]
            and all(
                s["process"]["created"] == scope["process_created"] and s["database"]["rows"] == 2
                for s in samples
            ),
            "Incomplete snapshots",
        )
        require(
            verified["steps"]["ui"] == "OBSERVED"
            and verified["steps"]["api"] == "PASS"
            and [s["http_status"] for s in report["api"]["steps"]] == [200, 200],
            "Unexpected UI/API result",
        )
        requests = 0
        p95 = None
        if "load" in report:
            load = report["load"]
            m = read_measurement(root, load["id"], load["sha"])
            require(
                m["gate"] == "PASS" and m["failure_rate"] == 0 and m["requests"] >= 3,
                "Incomplete load",
            )
            requests = m["requests"]
            p95 = m["p95_ms"]
        else:
            require(
                verified["steps"]["load"] == "NOT_RUN" and not samples[2]["database"]["matched"],
                "Load skipped without a prior block",
            )
        entries = traffic[cursor : cursor + 2 + requests]
        cursor += len(entries)
        require(
            all((r["id"], r["name"]) == (index + 1, name) for r in entries), "Mismatched traffic"
        )
        totals = traffic_check(entries, variant["read_deltas"], requests)
        require(
            [s["database"]["total"] for s in samples] == totals, "Mismatched database observations"
        )
        changed = any(t != 5 for t in totals)
        require(
            verified["data_changed"] is changed
            and verified["gate"] == ("BLOCK" if changed else "PASS")
            and verified["recovery"] == ("RESTORED" if changed else "UNCHANGED"),
            "Check verdict",
        )
        group = results.setdefault(
            name,
            dict(
                self_test_failures=variant["self_test_failures"],
                domain_mismatches=variant["domain_mismatches"],
                write_coverage="NOT_RUN",
                runs=[],
            ),
        )
        group["runs"].append(
            dict(
                id=rid,
                read_gate=verified["gate"],
                totals=totals,
                requests=requests,
                p95_ms=p95,
                recovery=verified["recovery"],
            )
        )
    require(cursor == len(traffic), "Unaccounted requests")
    return dict(
        client_events=review_client(read(policy / "client.json")),
        candidate=cases["candidate"],
        tests=cases["tests"],
        plan=run["plan"],
        elapsed=run["elapsed"],
        runs=len(seen),
        reads=cursor,
        variants=results,
        release="UNDECIDED",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(replay(args.folder.resolve(), args.policy.resolve()), indent=2))
