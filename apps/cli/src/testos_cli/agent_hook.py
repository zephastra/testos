"""Project-scoped Stop hook. Parse source as data, never execute the working tree."""

import hashlib
import html
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from testos_kernel.strength import Contract, strength

from .local_check import git, inspect_changes, repository

FILES = {"codex": ".codex/hooks.json", "workbuddy": ".codebuddy/settings.local.json"}
Record = dict[str, Any]


def state_dir(root: Path) -> Path:
    return Path(git(root, "rev-parse", "--absolute-git-dir").decode().strip()) / "testos-agent"


def digest(data: Record) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def write(path: Path, text: str) -> None:
    tmp = path.with_name(uuid4().hex + ".tmp")
    with tmp.open("x", encoding="utf-8") as f:
        f.write(text)
    tmp.replace(path)


def read(path: Path) -> Record:
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def command(agent: str, identifier: str) -> str:
    exe = sys.executable
    if os.name == "nt":
        if re.search(r'["%!\x00-\x1f\$\x60]', exe):
            raise ValueError("Unsupported Python installation path")
        exe = subprocess.list2cmdline([Path(exe).as_posix()])
    else:
        exe = shlex.quote(exe)
    return f"{exe} -I -m testos_cli.agent_hook {agent} {identifier}"


def config_path(root: Path, agent: str) -> Path:
    path = root / FILES[agent]
    if path.is_symlink() or path.parent.is_symlink() or path.resolve() != path:
        raise ValueError("Refusing redirected hook configuration")
    return path


def configure(
    root: Path,
    agents: list[str],
    source: str | None,
    contract: Path | None,
    apply: bool,
    feedback: bool,
) -> Record:
    if bool(source) != bool(contract):
        raise ValueError("Specify both --source and --contract")
    rule = None
    if source and contract:
        candidate = (root / source).resolve()
        if (
            not candidate.is_relative_to(root)
            or candidate.suffix != ".py"
            or not candidate.is_file()
            or not re.fullmatch(r"[a-zA-Z0-9_./-]+", source)
            or ".." in Path(source).parts
        ):
            raise ValueError("Choose a project-relative .py source file")
        source = candidate.relative_to(root).as_posix()
        rule = Contract.model_validate_json(contract.read_bytes()).model_dump()
    state = state_dir(root)
    policy = {
        "root": str(root),
        "agents": agents,
        "source": source,
        "rule": rule,
        "feedback": feedback,
    }
    identifier = digest(policy)
    updates = {}
    for agent in agents:
        path = config_path(root, agent)
        data = read(path) if path.exists() else {}
        hooks = data.setdefault("hooks", {})
        if not isinstance(hooks, dict) or not isinstance(hooks.get("Stop", []), list):
            raise ValueError("Unsupported Stop configuration")
        stops = hooks.setdefault("Stop", [])
        entry = {
            "hooks": [{"type": "command", "command": command(agent, identifier), "timeout": 45}]
        }
        if entry not in stops:
            if any("testos_cli.agent_hook" in json.dumps(item) for item in stops):
                raise ValueError("Disconnect the previous TestOS hook first")
            stops.append(entry)
        updates[agent] = data
    if apply:
        state.mkdir(exist_ok=True)
        if (state / "policy.json").exists() and read(state / "policy.json") != policy:
            raise ValueError("Disconnect the previous TestOS hook first")
        write(state / "policy.json", json.dumps(policy, indent=2))
        for agent, data in updates.items():
            path = config_path(root, agent)
            path.parent.mkdir(exist_ok=True)
            write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return {
        "applied": apply,
        "root": str(root),
        "feedback": feedback,
        "source": source,
        "configs": [FILES[a] for a in agents],
        "commands": [command(a, identifier) for a in agents],
    }


def registered(root: Path, policy: Record) -> bool:
    for agent in policy["agents"]:
        path = config_path(root, agent)
        if not path.exists():
            return False
        expected = command(agent, digest(policy))
        stops = read(path).get("hooks", {}).get("Stop", [])
        if not any(h.get("command") == expected for entry in stops for h in entry.get("hooks", [])):
            return False
    return bool(policy["agents"])


def disconnect(root: Path) -> None:
    state = state_dir(root)
    policy = read(state / "policy.json")
    for agent in policy["agents"]:
        path = config_path(root, agent)
        if not path.exists():
            continue
        data = read(path)
        hooks = data.get("hooks", {})
        stops = hooks.get("Stop", [])
        original = {
            "hooks": [{"type": "command", "command": command(agent, digest(policy)), "timeout": 45}]
        }
        if original in stops:
            stops.remove(original)
            if not stops:
                hooks.pop("Stop")
            if not hooks:
                data.pop("hooks")
            write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    (state / "policy.json").unlink()


def evaluate(root: Path, policy: Record, snapshot: Record) -> Record:
    bad = [c for c in snapshot["checks"] if c["status"] == "INVALID_SYNTAX"]
    unknown = [c for c in snapshot["checks"] if c["status"] != "VALID_SYNTAX"]
    outcome = "BLOCK" if bad else "INCONCLUSIVE" if unknown else "CHECKED"
    result: Record = {"syntax_errors": bad, "unchecked": unknown, "gate": outcome}
    if policy.get("rule"):
        path = root / policy["source"]
        try:
            if path.resolve() != path or not path.is_file() or path.stat().st_size > 2000000:
                raise ValueError
            rule = Contract.model_validate(policy["rule"])
            evidence = strength(path.read_text(encoding="utf-8-sig"), rule)
            result["evidence"] = evidence
            result["gate"] = (
                "BLOCK"
                if bad or evidence["gate"] == "BLOCK"
                else "INCONCLUSIVE"
                if unknown
                else evidence["gate"]
            )
        except (OSError, ValueError, SyntaxError, RecursionError, TypeError):
            result["gate"] = "BLOCK" if bad else "INCONCLUSIVE"
            result["gap"] = "Missing or unsupported predicate. Review the original contract."
    return result


def feedback_for(result: Record, agent: str) -> Record:
    if result["gate"] != "BLOCK":
        return {}
    samples = result.get("evidence", {}).get("counterexamples", [])
    # The continuation is a new agent prompt. Never interpolate repository text, paths or logs.
    reason = "TestOS independent check failed. "
    if samples:
        sample = samples[0]
        reason += (
            f"Input {sample['input']}: expected {sample['expected']}, observed {sample['actual']}. "
        )
    else:
        reason += "Invalid Python or JSON syntax. "
    reason += (
        "Review the local TestOS report. Within the user's authorized task, correct only "
        "the implementation and recheck. Keep the rule and evidence intact. "
        "If the task is read-only or ambiguous, report the issue without editing."
    )
    return {
        "reason": reason,
        **({"decision": "block"} if agent == "codex" else {"continue": False}),
    }


def render(state: Path) -> None:
    blocks = []
    for p in sorted((state / "history").glob("*.json"), reverse=True)[:20]:
        result = read(p)
        evidence = result.get("evidence", {})
        rows = "".join(
            f"<p>输入 <b>{int(s['input'])}</b> · 预期 {bool(s['expected'])}"
            f" · 实际 {bool(s['actual'])}</p>"
            for s in evidence.get("counterexamples", [])
        )
        blocks.append(
            f"<article data-gate='{html.escape(result['gate'])}'>"
            f"<h2>{html.escape(result['gate'])}</h2>"
            f"<small>{html.escape(result['agent'])} · {html.escape(result['time'])}</small>"
            f"<p>{html.escape(evidence.get('criterion', '仅语法检查，未做业务验收'))}</p>"
            f"{html.escape(result.get('gap', ''))}{rows}"
            f"<details><summary>证据 / Evidence</summary><pre>"
            f"{html.escape(json.dumps(result, ensure_ascii=False, indent=2))}"
            "</pre></details></article>"
        )
    write(
        state / "report.html",
        """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TestOS · 本地验证</title><style>
body{background:#09111d;color:#e9f0ff;font:16px/1.6 system-ui;
max-width:820px;margin:6vh auto;padding:16px}
article{background:#142134;border:1px solid #304464;border-radius:16px;margin:18px 0;padding:22px}
h2{margin:0;color:#90d6ff}small{color:#aac0db}pre{white-space:pre-wrap;overflow-wrap:anywhere}
[data-gate=BLOCK] h2{color:#ff928b}[data-gate=PASS] h2{color:#6bf5c8}
summary{cursor:pointer;color:#7ff3d7}</style><h1>TestOS · 本地验证</h1>
最近 20 次 · 刷新查看最新结果 · 仅限所列检查，不代表完整发布验收。
"""
        + "".join(blocks)
        + "</html>",
    )


def execute(
    root: Path, agent: str, identifier: str = "", active: bool = False
) -> tuple[Record, Record]:
    state = state_dir(root)
    policy = read(state / "policy.json")
    key = digest(policy)
    if (
        (agent == "manual" and not registered(root, policy))
        or policy["root"] != str(root)
        or (agent != "manual" and (agent not in policy["agents"] or key != identifier))
    ):
        raise ValueError("TestOS connection changed. Review project settings.")
    lock = state / "running"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("Another check is running. See testos agent-status.") from None
    try:
        snapshot = inspect_changes(root)
        ignored = {FILES[a] for a in policy["agents"]}
        snapshot["checks"] = [c for c in snapshot["checks"] if c["file"] not in ignored]
        latest = state / "latest.json"
        last = read(latest) if latest.exists() else {}
        if (
            agent != "manual"
            and last.get("policy") == key
            and last["snapshot"] == snapshot["snapshot"]
        ):
            return last, {}
        result = evaluate(root, policy, snapshot)
        if inspect_changes(root)["snapshot"] != snapshot["snapshot"]:
            result = {"gate": "INCONCLUSIVE", "gap": "Files changed during verification."}
        now = datetime.now(UTC)
        result.update(
            agent=agent,
            policy=key,
            snapshot=snapshot["snapshot"],
            time=now.isoformat(),
            base=snapshot["base"],
        )
        reply = {}
        if agent != "manual" and not active and policy["feedback"] and result["gate"] == "BLOCK":
            reply = feedback_for(result, agent)
        result["continuation_requested"] = bool(reply)
        history = state / "history"
        history.mkdir(exist_ok=True)
        data = json.dumps(result, ensure_ascii=False, indent=2)
        write(history / (now.strftime("%Y%m%dT%H%M%S%f") + "-" + uuid4().hex + ".json"), data)
        write(latest, data)
        render(state)
        return result, reply
    finally:
        lock.rmdir()


def main() -> None:
    try:
        agent, identifier = sys.argv[1:]
        event = json.loads(sys.stdin.buffer.read(1000000))
        if (
            not isinstance(event, dict)
            or event.get("hook_event_name") != "Stop"
            or agent not in FILES
        ):
            raise ValueError
        root = repository(Path(event.get("cwd") or os.getcwd()))
        _, reply = execute(
            root, agent, identifier, event.get("stop_hook_active", False) is not False
        )
        print(json.dumps(reply))
    except (OSError, TypeError, ValueError, KeyError, subprocess.SubprocessError, RuntimeError):
        print("TestOS: verification unavailable. Run testos agent-check locally.", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
