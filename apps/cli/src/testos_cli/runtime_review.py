"""Bounded runtime mutation in disposable trusted project copies."""

import ast
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from .engine_store import node_selection
from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]
CHANGES = {
    ">": ">=",
    "<": "<=",
    ">=": ">",
    "<=": "<",
    "==": "!=",
    "!=": "==",
    "===": "!==",
    "!==": "===",
}
SYMBOLS = {ast.Gt: ">", ast.Lt: "<", ast.GtE: ">=", ast.LtE: "<=", ast.Eq: "==", ast.NotEq: "!="}
SUFFIXES = {".py", ".js", ".ts", ".mjs", ".cjs", ".mts", ".cts"}
METHOD = "runtime-mutation/v1"


def points(text: str, python: bool) -> list[Record]:
    result = []
    encoded = text.encode()

    def mark(line: int, index: int, op: str) -> None:
        result.append(dict(line=line, offset=index, original=op, replacement=CHANGES[op]))

    if python:
        lines = text.encode().splitlines(keepends=True)
        offsets = [0]
        for row in lines:
            offsets.append(offsets[-1] + len(row))
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.Compare):
                continue
            left = node.left
            for op, right in zip(node.ops, node.comparators, strict=True):
                sign = SYMBOLS.get(type(op))
                if sign and left.end_lineno and left.end_col_offset is not None:
                    start = offsets[left.end_lineno - 1] + left.end_col_offset
                    end = offsets[right.lineno - 1] + right.col_offset
                    gap = encoded[start:end]
                    if b"#" not in gap and gap.count(sign.encode()) == 1:
                        mark(
                            left.end_lineno + gap.split(sign.encode())[0].count(b"\n"),
                            start + gap.index(sign.encode()),
                            sign,
                        )
                left = right
    else:
        # Only single-line numeric guards. Skip uncertain lexical contexts.
        if "/*" in text or chr(96) in text or "\\\r\n" in text or "\\\n" in text:
            return []
        offset = 0
        for i, row_text in enumerate(text.splitlines(keepends=True), 1):
            match = re.match(
                r"^\s*(?:if\s*\(\s*|return\s+)(?:[A-Za-z_$][\w$]*\.)*[A-Za-z_$][\w$]*\s*(===|!==|==|!=|<=|>=|<|>)\s*-?\d+(?=\s*(?:[);]|$|&&|\|\|))",
                row_text,
            )
            if match:
                mark(i, offset + len(row_text[: match.start(1)].encode()), match[1])
            offset += len(row_text.encode())
    return sorted(result, key=lambda p: p["offset"])


def read_files(root: Path, names: list[str]) -> dict[str, bytes]:
    data = {}
    if len(names) > 150 or len(set(names)) != len(names):
        raise ValueError("Choose distinct files (up to 150)")
    total = 0
    for name in names:
        path = root / name
        if (
            not re.fullmatch(r"[\w./-]+", name)
            or name.startswith("-")
            or path.suffix not in SUFFIXES
            or any(p.startswith(".") for p in Path(name).parts)
            or not path.is_relative_to(root)
            or path.resolve() != path
            or not path.is_file()
            or path.stat().st_size > 500000
            or path.relative_to(root).as_posix() != name
        ):
            raise ValueError("Use regular project-relative source and test files")
        data[name] = path.read_bytes()
        total += len(data[name])
        if total > 5000000:
            raise ValueError("Selected files exceed 5 MB")
    return data


def save(
    root: Path,
    source: str,
    test: str,
    include: list[str],
    limit: int,
    focus: int | None = None,
    extra: Record | None = None,
    *,
    parent: str | None = None,
    preview: bool = False,
) -> Path:
    root = root.resolve(strict=True)
    files = read_files(root, [source, test, *include])
    python = source.endswith(".py")
    if extra and ({"test_testos_extra.py", "testos-extra.mjs"} & files.keys()):
        raise ValueError("Reserved supplement filename")
    if test.endswith(".py") != python or not 1 <= limit <= 20:
        raise ValueError("Choose matching languages and 1–20 mutations")
    sites = points(files[source].decode("utf8"), python)
    if focus is not None:
        sites = [p for p in sites if p["line"] == focus]
    if not sites:
        raise ValueError("No supported comparison at this location")
    plan = {
        "method": METHOD,
        "project": fingerprint(str(root)),
        "source": source,
        "test": test,
        "driver": "pytest" if python else "node:test",
        "managed_node": None if python else node_selection()[1],
        "limit": limit,
        "focus": focus,
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
        "runner": fingerprint(Path(__file__).read_text(encoding="utf8")),
        "sites": sites[:limit],
        "available": len(sites),
        "supplement": extra,
    }
    if parent:
        plan["parent"] = parent
    folder = home(root) / fingerprint(plan)
    if preview:
        return folder / "runtime.json"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "runtime.json"
    if not path.exists():
        with path.open("x", encoding="utf8") as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)
    if json.loads(path.read_text(encoding="utf8")) != plan:
        raise ValueError("Plan changed")
    return path


def load(root: Path, key: str, *, updating: bool = False) -> tuple[Record, dict[str, bytes]]:
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid plan ID")
    plan = json.loads((home(root) / key / "runtime.json").read_text(encoding="utf8"))
    if (
        fingerprint(plan) != key
        or plan["method"] != METHOD
        or plan["project"] != fingerprint(str(root))
    ):
        raise ValueError("Invalid plan")
    files = read_files(root, list(plan["files"]))
    if (
        any(
            hashlib.sha256(v).hexdigest() != plan["files"][k]
            for k, v in files.items()
            if not updating or k != plan["source"]
        )
        or fingerprint(Path(__file__).read_text(encoding="utf8")) != plan["runner"]
    ):
        raise ValueError("Files or driver changed. Review a new plan.")
    return plan, files


# Node can synthesize a passing subtest named after a file with no tests.
# Count completed leaf tests, never TAP text printed by the application.
NODE_REPORTER = r"""
import {resolve} from 'node:path';
export default async function* report(events) {
    const ran = [], failed = [];
    let counts, incomplete = false;
    for await (const {type, data} of events) {
        if (type === 'test:summary') counts = data.counts;
        if (type !== 'test:pass' && type !== 'test:fail') continue;
        if (data.details?.type === 'suite') {
            if (type === 'test:fail' && data.details.error?.failureType !== 'subtestsFailed')
                incomplete = true;
            continue;
        }
        if (data.skip || data.todo) continue;
        if (!data.file || data.details?.type !== 'test' ||
            (data.line === 1 && resolve(data.name) === resolve(data.file))) {
            incomplete = true;
            continue;
        }
        ran.push(data.name);
        if (type === 'test:fail') {
            if (data.details.error?.cause?.code === 'ERR_ASSERTION') failed.push(data.name);
            else incomplete = true;
        }
    }
    const pending = !!(counts?.skipped || counts?.todo || counts?.cancelled);
    incomplete ||= !counts || counts.tests !== ran.length || counts.failed !== failed.length ||
        counts.passed !== ran.length - failed.length;
    yield JSON.stringify([ran,failed,incomplete,pending]);
}
"""


PYTEST = r"""
import doctest
import sys,json
from pathlib import Path
import pytest
# Tests may replace argv while exercising a CLI. Pin the original target first.
_source_path=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(Path.cwd()))
class Evidence:
    def __init__(self):
        self.ran=[]
        self.failed=[]
        self.errors=0
        self.collection_failed=False
    def pytest_collectreport(self,report):
        if report.failed:
            self.collection_failed=True
            self.errors+=1
    def pytest_runtest_makereport(self,item,call):
        if call.when!="call" or not call.excinfo:
            return
        # A missing expected exception is reported as pytest.Failed, not AssertionError.
        missing_exception = (call.excinfo.type is pytest.fail.Exception and
                             str(call.excinfo.value).startswith("DID NOT RAISE "))
        # A doctest output mismatch is a failed check. UnexpectedException remains an error.
        mismatch = call.excinfo.errisinstance((AssertionError, doctest.DocTestFailure))
        if mismatch or missing_exception:
            self.failed.append(item.nodeid)
    def pytest_runtest_logreport(self,report):
        if report.when=="call" and not report.skipped:
            self.ran.append(report.nodeid)
        if report.skipped: self.errors+=1
        if report.failed:
            if report.when!="call" or report.nodeid not in self.failed:
                self.errors+=1
e=Evidence()
# Never inherit pytest settings or node IDs from ancestors of the temporary copy.
with Path(".testos-run.ini").open("x",encoding="utf8") as config:
    config.write("[pytest]\n")
rc=pytest.main(["-c",".testos-run.ini","--rootdir=.","-q","--tb=short",
                "-p","no:cacheprovider","--noconftest",*sys.argv[2:]],plugins=[e])
def _loaded_source():
    # Try the canonical module first. Still resolve it, and keep the fallback for aliases.
    modules=list(sys.modules.values())
    target=str(_source_path)
    for m in modules:
        path=getattr(m,"__file__",None)
        if isinstance(path,str) and path==target and Path(path).resolve()==_source_path:
            return True
    return any(getattr(m,"__file__",None) and Path(m.__file__).resolve()==_source_path
               for m in modules)
seen=_loaded_source()
Path(".proof").write_text(json.dumps([seen,e.ran,e.failed,e.errors,e.collection_failed]))
raise SystemExit(rc)
"""


def trial(plan: Record, files: dict[str, bytes], site: Record | None) -> Record:
    with tempfile.TemporaryDirectory(prefix="testos-mut-") as tmp:
        work = Path(tmp)
        for name, raw in files.items():
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if name == plan["source"] and site:
                start = site["offset"]
                raw = (
                    raw[:start]
                    + site["replacement"].encode()
                    + raw[start + len(site["original"]) :]
                )
            dest.write_bytes(raw)
        tests = [plan["test"]]
        if plan["supplement"]:
            tests.append(write_test(work, plan))
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "LANG", "PATH"}
        }
        python = plan["driver"] == "pytest"
        if python:
            env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
            program = PYTEST
            if plan.get("observe"):
                from .observations import BOOTSTRAP

                program = BOOTSTRAP + PYTEST.replace(
                    "e=Evidence()", "e=Evidence()\n_begin()"
                ).replace("seen=_loaded_source()", "_finish()\nseen=_loaded_source()")
            cmd = [
                plan.get("python") or sys.executable,
                "-I",
                "-B",
                "-c",
                program,
                plan["source"],
                *tests,
            ]
        else:
            env["NODE_V8_COVERAGE"] = str(work / ".coverage")
            node, pin = node_selection()
            if plan.get("managed_node") != pin:
                raise ValueError("Node.js package changed. Review a new plan.")
            if not node:
                return {"status": "NO_NODE"}
            reporter = base64.b64encode(NODE_REPORTER.encode()).decode("ascii")
            cmd = [
                node,
                "--test",
                "--test-isolation=none",
                "--test-reporter=data:text/javascript;base64," + reporter,
                "--test-reporter-destination=.proof",
                *tests,
            ]
        try:
            with (work / ".log").open("wb") as log:
                proc = subprocess.run(
                    cmd,
                    cwd=work,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=plan.get("timeout_seconds", 15),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            if python and not (work / ".proof").exists():
                from .native_project import diagnostic

                with (work / ".log").open("rb") as logfile:
                    return dict(status="UNVERIFIED", reason=diagnostic(logfile.read(500000)))
            if python:
                seen, ran, failed, errors, collection_failed = json.loads(
                    (work / ".proof").read_text()
                )
            else:
                uri = (work / plan["source"]).as_uri()
                urls = {
                    s["url"]
                    for path in (work / ".coverage").glob("*.json")
                    for s in json.loads(path.read_text(encoding="utf8"))["result"]
                }
                seen = uri in urls
                proof = work / ".proof"
                if not proof.is_file() or not 0 < proof.stat().st_size <= 500000:
                    return dict(status="UNVERIFIED", reason="node:test 未取得完整执行证据")
                ran, failed, errors, pending = json.loads(proof.read_bytes())
                if pending or not ran:
                    return dict(
                        status="UNVERIFIED",
                        loaded=seen,
                        tests=len(ran),
                        reason="node:test 存在跳过、待实现或取消的测试"
                        if pending
                        else "node:test 未确认有测试执行，请检查入口及框架",
                    )
            info: Record = {}
            if plan.get("observe"):
                if python:
                    trace = json.loads((work / ".observed").read_text(encoding="utf8"))
                    info["observed"] = trace
                else:
                    info["observed"] = {
                        "loaded": sorted(name for name in files if (work / name).as_uri() in urls)
                    }
            if not seen or not ran or errors:
                from .native_project import diagnostic

                with (work / ".log").open("rb") as logfile:
                    reason = diagnostic(logfile.read(500000))
                if python and collection_failed:
                    reason = f"pytest 收集测试失败 · 请检查导入依赖及测试数据 · {reason}"
                return {"status": "UNVERIFIED", "loaded": seen, "tests": len(ran), "reason": reason}
            status = (
                "PASS"
                if not failed and proc.returncode == 0
                else "ASSERTION"
                if failed and proc.returncode == 1
                else "ERROR"
            )
            return {
                **info,
                "status": status,
                "tests": len(ran),
                "suite": fingerprint(sorted(ran)),
                "failed": [fingerprint(t)[:12] for t in failed],
            }
        except subprocess.TimeoutExpired:
            return {"status": "TIMEOUT"}
        except (OSError, ValueError, KeyError, TypeError):
            return {"status": "ERROR"}


def run_runtime(root: Path, key: str) -> tuple[Record, Path]:
    root = root.resolve(strict=True)
    plan, files = load(root, key)
    base = trial(plan, files, None)
    rows = []
    if base["status"] == "PASS":
        for site in plan["sites"]:
            result = trial(plan, files, site)
            outcome = "INCONCLUSIVE"
            if result.get("suite") == base["suite"]:
                outcome = {"PASS": "SURVIVED", "ASSERTION": "DETECTED"}.get(
                    result["status"], outcome
                )
            rows.append({**site, **result, "outcome": outcome})
    control = trial(plan, files, None) if rows or base["status"] == "ASSERTION" else None
    if control != base:
        for row in rows:
            row["outcome"] = "INCONCLUSIVE"
    load(root, key)
    counts = {
        s: sum(r["outcome"] == s for r in rows) for s in ("SURVIVED", "DETECTED", "INCONCLUSIVE")
    }
    gate = (
        "BLOCK"
        if base["status"] == "ASSERTION" and control == base
        else "INCONCLUSIVE"
        if not rows or counts["INCONCLUSIVE"] or counts["SURVIVED"]
        else "PASS"
    )
    report = home(root) / key / f"runtime-{uuid4().hex}.json"
    data = {
        "plan": key,
        "baseline": base,
        "control": control,
        "cases": rows,
        "counts": counts,
        "gate": gate,
        "scope": "selected mutations only",
        "parent": plan.get("parent"),
        "verification": {
            "plan": {
                "protocol": "testos-verification/1",
                "origin": "local",
                "plan_ref": key,
                "target_kind": Path(plan["source"]).suffix[1:],
                "objective": "selected-mutation-detection",
                "methods": ["mutation"],
                "drivers": [plan["driver"]],
                "metrics": ["detected", "survived"],
                "observed_only": [],
            },
            "variant": "candidate",
            "gate": gate,
            "evidence_ref": report.name,
        },
        "report": report.name,
    }
    with report.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2)
    with (report.parent / ("feedback-" + report.name)).open("x", encoding="utf8") as stream:
        json.dump(
            {
                "plan": key,
                "gate": gate,
                "report": report.name,
                "baseline": base["status"],
                "survivor_lines": [c["line"] for c in rows if c["outcome"] == "SURVIVED"],
                "next": "review implementation" if gate == "BLOCK" else "review evidence",
                "preview_revision": ["testos", "mutate", str(root), "--revise-from", key],
            },
            stream,
            indent=2,
        )
    return data, report


def revise(root: Path, key: str, *, preview: bool = False) -> Path:
    plan, files = load(root, key, updating=True)
    source = plan["source"]
    if hashlib.sha256(files[source]).hexdigest() == plan["files"][source]:
        return home(root) / key / "runtime.json"
    return save(
        root,
        source,
        plan["test"],
        [n for n in files if n not in (source, plan["test"])],
        plan["limit"],
        plan["focus"],
        plan["supplement"],
        parent=key,
        preview=preview,
    )


def runtime_latest(root: Path, key: str) -> Record:
    try:
        folder = revise(root, key, preview=True).parent
        load(root, folder.name)
        path = max(folder.glob("runtime-*.json"), key=lambda p: p.stat().st_mtime_ns)
        data = json.loads(path.read_text(encoding="utf8"))
        if (
            data["plan"] != folder.name
            or data["report"] != path.name
            or data["gate"] not in ("BLOCK", "PASS", "INCONCLUSIVE")
        ):
            raise ValueError
        return {
            "gate": data["gate"],
            "gap": "",
            "evidence": {
                "runtime_plan": key,
                "checked_revision": folder.name,
                "report": path.name,
                "counts": data["counts"],
            },
        }
    except (OSError, ValueError, KeyError, SyntaxError, TypeError, RecursionError):
        return {
            "gate": "INCONCLUSIVE",
            "gap": "Review a new mutation plan and replay after changes.",
        }


def write_test(work: Path, plan: Record) -> str:
    spec = plan["supplement"]
    fn = spec["function"]
    module = Path(plan["source"]).with_suffix("").parts
    if not all(re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*", s) for s in [fn, *module]):
        raise ValueError("Expected a public function and simple module path")
    python = plan["driver"] == "pytest"
    name = "test_testos_extra.py" if python else "testos-extra.mjs"
    if python:
        lines = [f"from {'.'.join(module)} import {fn} as target"]
    else:
        lines = [
            "import test from 'node:test';",
            "import assert from 'node:assert/strict';",
            f"import {{ {fn} as target }} from './{plan['source']}';",
        ]
    for i, c in enumerate(spec["examples"]):
        args = c["args"]
        expected = c["expected"]
        if (
            not isinstance(args, list)
            or not 1 <= len(args) <= 6
            or not all(type(v) in (int, bool) and abs(v) <= 10**12 for v in [*args, expected])
        ):
            raise ValueError("Only bounded integer or boolean arguments and results")
        if python:
            lines.extend(
                [
                    f"def test_extra_{i}():",
                    f"    actual=target(*{args!r})",
                    f"    assert type(actual) is type({expected!r}) and actual == {expected!r}",
                ]
            )
        else:
            lines.append(
                f"test('extra {i}',()=>assert.strictEqual(target(...{json.dumps(args)}),"
                f"{json.dumps(expected)}));"
            )
    if not 1 <= len(spec["examples"]) <= 8:
        raise ValueError("Expected 1–8 examples")
    with (work / name).open("x", encoding="utf8") as stream:
        stream.write("\n".join(lines) + "\n")
    return name
