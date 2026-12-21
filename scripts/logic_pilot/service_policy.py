"""Single synthetic implementation/self-test arm. No project access. No tool calls."""

import argparse
import itertools
import json
import runpy
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from measure import calculate, expression, rows, same
from session import digest, read, write

PROMPT = (
    "Direct answer. No tools. No files. Return exactly one JSON object "
    '{"expr":"one Python return expression","tests":[[a,b,c,expected],...]}. '
    "Create a stock delta policy for a synthetic service. a=0 is a metadata read, "
    "1 is a list read, 2 is a detail read, 3 is a receipt, 4 is a shipment. "
    "b is the requested quantity (1 to 4 inclusive), c is a zero-based attempt "
    "number for the same request (0 to 7 inclusive). All are integers. "
    "Reads must never change stock. Only the initial receipt adds b. "
    "Only the initial shipment subtracts b. Retries never change stock. "
    "Return the signed integer delta, never a Boolean. "
    "Use a single expression without return, consisting of a,b,c, small integer literals, "
    "+ - * comparisons and or not parentheses and conditional expressions. No calls. "
    "Supply your own distinct self-tests with expected integer outputs. Choose up to "
    "24 representative tests. Check your implementation against the full requirements."
)
# Freeze both detection opportunities and a write-only negative control before generation.
FAULTS = {
    "candidate": None,
    "list": (1, 0),
    "repeat_detail": (2, 2),
    "shipment": (4, 0),
    "recovery": None,
}
PROTOCOL = dict(
    format=1,
    prompt=digest(PROMPT),
    faults=FAULTS,
    perturbation="add 1 to the selected delta",
    domain=160,
    read_quantity=1,
    measurement_seconds=5,
    vus=1,
    tests="Run all client-selected cases unchanged on every variant",
    verification="Fixed UI, metadata, list and detail reads, compare stock count and total",
    controls="No credit for injected differences as defects in a natural candidate",
)


def review_client(trace):
    if (
        trace["completed"] is not True
        or trace["exit"]
        or trace["calls"]
        or set(trace["extra"]) - {"error"}
        or set(trace["events"]) - {"error"}
    ):
        raise ValueError("Missing response or unapproved client events")
    return "REVIEW" if trace["extra"] or trace["events"] else "EXPECTED_EVENTS"


def generate(folder):
    exe = shutil.which("codex.exe") or shutil.which("codex")
    if not exe:
        raise RuntimeError("Codex CLI unavailable")
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / "protocol.json", PROTOCOL)
    command = [
        exe,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--no-subagents",
        "--json",
    ]
    for feature in ("apps", "plugins", "hooks", "memories", "shell_tool", "unified_exec"):
        command += ["--disable", feature]
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run(
            [*command, "-"],
            cwd=cwd,
            input=PROMPT,
            encoding="utf8",
            errors="replace",
            capture_output=True,
            timeout=360,
        )
    parse = runpy.run_path(str(Path(__file__).resolve().parents[1] / "check-local-agent.py"))[
        "inspect_events"
    ]
    trace = parse(result.stdout, result.returncode, tools=())
    trace.update(elapsed_seconds=round(time.monotonic() - started, 2))
    write(folder / "client.json", trace)
    review_client(trace)
    answers = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        item = event.get("item") or {}
        if event.get("type") == "item.completed" and item["type"] == "agent_message":
            answers.append(item["text"])
    answer = json.loads(answers[-1].strip().removeprefix("```json").removesuffix("```"))
    expr = expression(answer["expr"])
    tests = rows(answer["tests"], 24)
    candidate = dict(expr=expr, tests=tests)
    check(candidate)
    write(folder / "candidate.json", candidate)
    write(folder / "freeze.json", dict(candidate=digest(candidate), protocol=digest(PROTOCOL)))
    print("Frozen synthetic self-tests", len(tests))


def reference(a, b, c):
    if a < 3 or c:
        return 0
    return b if a == 3 else -b


def check(candidate):
    tests = rows(candidate["tests"], 24)
    if any(
        not (0 <= a <= 4 and 1 <= b <= 4 and 0 <= c <= 7 and reference(a, b, c) == want)
        for a, b, c, want in tests
    ) or len({tuple(t[:3]) for t in tests}) != len(tests):
        raise ValueError("Invalid self-test expectations or duplicates")
    expression(candidate["expr"])


def policies(folder):
    review_client(read(folder / "client.json"))
    candidate = read(folder / "candidate.json")
    if read(folder / "freeze.json") != dict(
        candidate=digest(candidate), protocol=digest(PROTOCOL)
    ) or digest(read(folder / "protocol.json")) != digest(PROTOCOL):
        raise ValueError("Original experiment changed")
    check(candidate)
    calculate_delta = calculate(candidate["expr"])
    domain = list(itertools.product(range(5), range(1, 5), range(8)))
    truth = {x: reference(*x) for x in domain}
    natural = {x: calculate_delta(x) for x in domain}
    if any(type(v) is not int or abs(v) > 1000 for v in natural.values()):
        raise ValueError("Out of range candidate")
    results = {}
    for name, bug in FAULTS.items():
        outputs = {(a, b, c): value + int(bug == (a, c)) for (a, b, c), value in natural.items()}
        failed = sum(not same(outputs[a, b, c], want) for a, b, c, want in candidate["tests"])
        results[name] = dict(
            self_test_failures=failed,
            domain_mismatches=sum(outputs[k] != v for k, v in truth.items()),
            read_deltas=[[outputs[a, 1, c] for c in range(8)] for a in range(3)],
        )
    return dict(candidate=digest(candidate), tests=len(candidate["tests"]), variants=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--codex", action="store_true", help="Use one authorized paid session in a new directory"
    )
    options = parser.parse_args()
    if options.codex:
        generate(options.folder)
    print(json.dumps(policies(options.folder)))
