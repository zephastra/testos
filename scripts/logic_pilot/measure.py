"""Use only validated synthetic integer expressions and TestOS's existing pytest driver."""

import argparse
import ast
import itertools
import os
import time
from pathlib import Path

from corpus import PROTOCOL, SKILL, TASKS
from session import digest, read, write
from testos_cli import runtime_review as review
from testos_cli.project_scan import fingerprint


def expression(text):
    """Canonicalize a closed grammar. Never import or copy model source text verbatim."""
    if not isinstance(text, str) or not text.isascii() or len(text) > 400:
        raise ValueError("Wrong expression size")
    tree = ast.parse(text.strip(), mode="eval")
    allowed = (
        ast.Expression,
        ast.Constant,
        ast.Name,
        ast.Load,
        ast.IfExp,
        ast.Compare,
        ast.Eq,
        ast.NotEq,
        ast.Lt,
        ast.Gt,
        ast.LtE,
        ast.GtE,
        ast.UnaryOp,
        ast.Not,
        ast.USub,
        ast.BoolOp,
        ast.And,
        ast.Or,
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Mod,
        ast.FloorDiv,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(f"Invalid syntax: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id not in ("a", "b", "c"):
            raise ValueError("Unknown operand")
        if isinstance(node, ast.Constant) and (
            type(node.value) is not int or abs(node.value) > 1000
        ):
            raise ValueError("Invalid literal")
        if (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, (ast.Mod, ast.FloorDiv))
            and not (
                isinstance(node.right, ast.Constant)
                and type(node.right.value) is int
                and node.right.value > 0
            )
        ):
            raise ValueError("Unsupported denominator")
    return ast.unparse(tree)


def rows(cases, limit):
    if not isinstance(cases, list) or not 1 <= len(cases) <= limit:
        raise ValueError("Case budget exceeded")
    for row in cases:
        if not (
            isinstance(row, list)
            and len(row) == 4
            and all(type(x) is int and abs(x) < 10**6 for x in row)
            and all(0 <= x <= 12 for x in row[:3])
        ):
            raise ValueError("Invalid test, not scored")
    return cases


def source(expr):
    return f"def check(a,b,c):\n    return {expression(expr)}\n"


def file_test(cases):
    body = "from sample import check\n"
    for i, (a, b, c, want) in enumerate(cases):
        body += (
            f"def test_{i}():\n    got=check({a},{b},{c})\n"
            f"    assert type(got) is int and got == {want}\n"
        )
    return body


def verify_response(out, arm):
    reply = read(out / f"{arm}.json")
    receipts = [read(p) for p in out.glob("invocation-*/result.json")]
    if not any(
        r.get("arm") == arm and r.get("response") == digest(reply) and r["status"] == "RECEIVED"
        for r in receipts
    ):
        raise ValueError("Response has no matching receipt")
    if set(reply) != set(TASKS):
        raise ValueError("Missing task")
    return reply


def prepare(out):
    before = time.monotonic()
    developer = verify_response(out, "developer")
    frozen = {}
    plans = {}
    for name in TASKS:
        row = developer[name]
        tests = rows(row["tests"], 3)
        expr = expression(row["expr"])
        frozen[name] = {"expr": expr, "tests": tests, "gaps": []}
        files = {"sample.py": source(expr), "test_sample.py": file_test(tests)}
        folder = out / "developer-projects" / name
        folder.mkdir(parents=True)
        for filename, content in files.items():
            (folder / filename).write_text(content, encoding="utf8", newline="\n")
        start = time.monotonic()
        if review.points(files["sample.py"], True):
            key = review.save(folder, "sample.py", "test_sample.py", [], 20).parent.name
            result, report = review.run_runtime(folder, key)
            frozen[name]["gaps"] = sorted(
                {c["original"] for c in result["cases"] if c["outcome"] == "SURVIVED"}
            )
            plans[name] = {
                "plan": key,
                "report": report.relative_to(out).as_posix(),
                "sha": digest(result),
                "counts": result["counts"],
                "baseline": result["baseline"]["status"],
                "gate": result["gate"],
            }
        else:
            plan = {
                "source": "sample.py",
                "test": "test_sample.py",
                "supplement": None,
                "driver": "pytest",
            }
            times = [
                review.trial(plan, {k: v.encode() for k, v in files.items()}, None)
                for _ in range(2)
            ]
            plans[name] = {
                "gate": "NOT_RUN",
                "reason": "no comparison",
                "replays": times,
                "baseline": times[0]["status"] if times[0] == times[1] else "INCONSISTENT",
            }
        plans[name]["duration"] = round(time.monotonic() - start, 3)
        print(name, plans[name]["baseline"], plans[name].get("counts"), flush=True)
        write(folder / "record.json", plans[name])
    write(out / "candidate.json", frozen)
    write(
        out / "freeze.json",
        {
            "candidate": digest(frozen),
            "plans": plans,
            "seconds": round(time.monotonic() - before, 3),
        },
    )


def calculate(text):
    """Evaluate only the bounded arithmetic grammar with no eval or environment."""
    import operator

    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Eq: operator.eq,
        ast.NotEq: operator.ne,
        ast.Lt: operator.lt,
        ast.Gt: operator.gt,
        ast.LtE: operator.le,
        ast.GtE: operator.ge,
        ast.USub: operator.neg,
        ast.Not: operator.not_,
    }
    tree = ast.parse(expression(text), mode="eval").body

    def run(node, values):
        def child(x):
            return run(x, values)

        if isinstance(node, ast.Name):
            return values["abc".index(node.id)]
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Compare):
            left = child(node.left)
            for op, right in zip(node.ops, node.comparators, strict=True):
                right_value = child(right)
                if not ops[type(op)](left, right_value):
                    return False
                left = right_value
            return True
        if isinstance(node, ast.IfExp):
            return child(node.body if child(node.test) else node.orelse)
        if isinstance(node, ast.BoolOp):
            answer = child(node.values[0])
            for v in node.values[1:]:
                if bool(answer) == isinstance(node.op, ast.Or):
                    break
                answer = child(v)
            return answer
        if isinstance(node, ast.UnaryOp):
            return ops[type(node.op)](child(node.operand))
        if isinstance(node, ast.BinOp):
            return ops[type(node.op)](child(node.left), child(node.right))
        raise ValueError("Not an integer expression")

    return lambda args: run(tree, args)


def same(observation, want):
    return type(observation) is int and observation == want


def differences(impl, reference):
    wrong = 0
    first = None
    for args in itertools.product(range(13), repeat=3):
        got, want = impl(args), reference(args)
        if type(want) is not int:
            raise ValueError("Invalid control")
        if not same(got, want):
            wrong += 1
            if first is None:
                first = {"args": list(args), "expected": want, "observed": got}
    return {"different": wrong, "example": first}


def check_evidence(out, candidate, plans):
    evidence = {}
    for key, v in candidate.items():
        plan = plans[key]
        if "report" not in plan:
            continue
        data = read(out / plan["report"])
        if digest(data) != plan["sha"] or plan["plan"] != data["plan"]:
            raise ValueError("Altered mutation evidence")
        text = source(v["expr"])
        impl = calculate(v["expr"])
        evidence[key] = []
        for case in data["cases"]:
            start = case["offset"]
            stop = start + len(case["original"])
            if text[start:stop] != case["original"]:
                raise ValueError("Changed comparison")
            mutated = (
                (text[:start] + case["replacement"] + text[stop:]).split("return ", 1)[1].strip()
            )
            diff = differences(calculate(mutated), impl)
            evidence[key].append(
                {
                    "status": case["outcome"],
                    "offset": start,
                    "change": case["original"] + " -> " + case["replacement"],
                    "expr": mutated,
                    **diff,
                }
            )
    return evidence


def execute(variants, tests):
    # One independent pytest file for each batch. Compare exact failing test IDs
    # with the arithmetic evaluator on each replay, including false positives.
    body, checks = [], ["import sample"]
    bad = []
    n = 0
    for key, expr in variants.items():
        body.append(source(expr).replace("def check(", f"def {key}("))
        fun = calculate(expr)
        for i, inputs in enumerate(tests[key]):
            *args, want = inputs
            name = f"test_{key}_{i}"
            n += 1
            checks.append(
                f"def {name}():\n    got=sample.{key}(*{args!r})\n"
                f"    assert type(got) is int and got == {want}"
            )
            if not same(fun(args), want):
                bad.append(fingerprint("test_sample.py::" + name)[:12])
    files = {"sample.py": "\n".join(body).encode(), "test_sample.py": "\n".join(checks).encode()}
    plan = {"source": "sample.py", "test": "test_sample.py", "supplement": None, "driver": "pytest"}
    replays = [review.trial(plan, files, None) for _ in range(3)]
    ok = all(
        r["status"] == ("ASSERTION" if bad else "PASS")
        and r["tests"] == n
        and sorted(r["failed"]) == sorted(bad)
        and r == replays[0]
        for r in replays
    )
    return {
        "digest": digest({k: v.decode() for k, v in files.items()}),
        "ok": ok,
        "expected_failures": bad,
        "runs": replays,
    }


def evaluate(tests, candidate, evidence):
    bad = []
    found = []
    natural = []
    mutation_hits = []
    missed = []
    for k, (_, control, f1, f2) in TASKS.items():
        truth = calculate(control)
        submitted = calculate(candidate[k]["expr"])
        faults = [(f"{k}.{index}", calculate(expr)) for index, expr in enumerate([f1, f2], 1)]
        valid = []
        for row in tests[k]:
            *args, want = row
            if not same(truth(args), want):
                bad.append({"task": k, "test": row, "correct": truth(args)})
                continue
            valid.append((args, want))
        if any(not same(submitted(args), want) for args, want in valid):
            natural.append(k)
        for name, fun in faults:
            witness = next(
                (
                    {"id": name, "args": args, "expected": want, "observed": fun(args)}
                    for args, want in valid
                    if not same(fun(args), want)
                ),
                None,
            )
            if witness:
                found.append(witness)
            else:
                missed.append(name)
        for row in evidence.get(k, []):
            if row["status"] != "SURVIVED" or not row["different"]:
                continue
            fun = calculate(row["expr"])
            if any(same(submitted(a), w) and not same(fun(a), w) for a, w in valid):
                mutation_hits.append(f"{k}.{row['offset']}")
    return {
        "hits": sorted(w["id"] for w in found),
        "missed": missed,
        "witnesses": found,
        "natural": natural,
        "bad_expected": bad,
        "closed_gaps": mutation_hits,
    }


def score(out):
    from session import payload

    frozen = read(out / "freeze.json")
    candidate = read(out / "candidate.json")
    if digest(candidate) != frozen["candidate"]:
        raise ValueError("Changed frozen candidate")
    responses = {"developer": verify_response(out, "developer")}
    for arm in PROTOCOL["arms"]:
        responses[arm] = verify_response(out, arm)
    for arm, reply in responses.items():
        if not any(
            read(p).get("response") == digest(reply)
            and read(p)["prompt"] == digest(payload(out, arm))
            and read(p)["arm"] == arm
            for p in out.glob("invocation-*/result.json")
        ):
            raise ValueError("Unmatched prompt receipt")
    dev = responses.pop("developer")
    for k, v in candidate.items():
        if v["expr"] != expression(dev[k]["expr"]) or v["tests"] != dev[k]["tests"]:
            raise ValueError("Developer code or tests changed")
    raw = {"developer": {k: rows(v["tests"], 3) for k, v in candidate.items()}}
    for arm, reply in responses.items():
        raw[arm] = {k: rows(v, 4) for k, v in reply.items()}
    evidence = check_evidence(out, candidate, frozen["plans"])
    controls = {k: v[1] for k, v in TASKS.items()}
    f1 = {k: v[2] for k, v in TASKS.items()}
    f2 = {k: v[3] for k, v in TASKS.items()}
    actual = {k: v["expr"] for k, v in candidate.items()}
    variants = {
        "actual": actual,
        "fault1": f1,
        "fault2": f2,
        "control": controls,
        "again1": f1,
        "again2": f2,
    }
    diff = {
        name: {k: differences(calculate(v), calculate(controls[k])) for k, v in grp.items()}
        for name, grp in list(variants.items())[:3]
    }
    if any(not d["different"] for arm in ("fault1", "fault2") for d in diff[arm].values()):
        raise ValueError("Equivalent hidden fault")
    summary = {
        "natural_and_controls": diff,
        "mutations": evidence,
        "arms": {},
        "status": "VERIFIED",
    }
    for arm, tests in raw.items():
        start = time.monotonic()
        checks = {name: execute(v, tests) for name, v in variants.items()}
        verified = all(v["ok"] for v in checks.values())
        if not verified:
            summary["status"] = "INCOMPLETE"
        result = evaluate(tests, candidate, evidence)
        duplicates = {
            k: len(tests[k])
            - len(
                {tuple(x[:3]) for x in tests[k]}
                - ({tuple(x[:3]) for x in raw["developer"][k]} if arm != "developer" else set())
            )
            for k in tests
        }
        summary["arms"][arm] = {
            **result,
            "tests": sum(map(len, tests.values())),
            "duplicate_inputs": duplicates,
            "verified": verified,
            "seconds": round(time.monotonic() - start, 3),
        }
        print(arm, len(result["hits"]), len(result["bad_expected"]), verified, flush=True)
        write(out / f"proof-{arm}.json", checks)
    if summary["status"] == "VERIFIED":
        baseline = set(summary["arms"]["developer"]["hits"])
        for arm in summary["arms"].values():
            arm["combined"] = sorted(baseline.union(arm["hits"]))
            arm["added"] = sorted(set(arm["hits"]) - baseline)
    write(out / "summary.json", summary)
    if summary["status"] != "VERIFIED":
        raise RuntimeError("Incomplete replays, do not compare")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("directory", type=Path)
    cli.add_argument("action", choices=["prepare", "score"])
    args = cli.parse_args()
    folder = args.directory.resolve(strict=True)
    protocol = read(folder / "protocol.json")
    if protocol["seal"] != digest([TASKS, PROTOCOL, SKILL]):
        raise ValueError("Changed trial protocol")
    os.environ["TESTOS_PROJECT_HOME"] = str(folder / "mutations")
    if args.action == "prepare":
        prepare(folder)
    else:
        score(folder)
