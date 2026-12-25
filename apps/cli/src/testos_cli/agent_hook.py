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

from testos_kernel.machines import compare, validate
from testos_kernel.strength import Contract, strength

from .local_check import git, inspect_changes, repository
from .project_history import checked_plan
from .project_history import latest as review_latest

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
        package = Path(exe).parent.parent
        launcher = package / "resources" / "testos_cli.agent_hook.py"
        if launcher.is_file() and Path(__file__).resolve().is_relative_to(
            package / "modules"
        ):
            return subprocess.list2cmdline([
                Path(exe).as_posix(), "-I", "-S", "-B", launcher.as_posix(), agent, identifier
            ])
        exe = subprocess.list2cmdline([Path(exe).as_posix()])
    else:
        exe = shlex.quote(exe)
    return f"{exe} -I -m testos_cli.agent_hook {agent} {identifier}"


def config_file(agent: str, policy: Record) -> str:
    if agent == "workbuddy" and policy.get("workbuddy_desktop") is True:
        return ".workbuddy/settings.local.json"
    return FILES[agent]


def config_path(root: Path, agent: str, policy: Record) -> Path:
    path = root / config_file(agent, policy)
    if path.is_symlink() or path.parent.is_symlink() or path.resolve() != path:
        raise ValueError("Refusing redirected hook configuration")
    return path


EDIT_TOOLS = ("Edit", "Write", "MultiEdit")


def hook_entries(agent: str, policy: Record) -> dict[str, Record]:
    action = {"type": "command", "command": command(agent, digest(policy)), "timeout": 45}
    entries: dict[str, Record] = {"Stop": {"hooks": [action]}}
    if agent == "workbuddy" and policy.get("post_edit") is True:
        entries["PostToolUse"] = {"matcher": "^(" + "|".join(EDIT_TOOLS) + ")$", "hooks": [action]}
    return entries


def configure(
    root: Path,
    agents: list[str],
    source: str | None,
    contract: Path | None,
    apply: bool,
    feedback: bool,
    review_plan: str | None = None,
    *,
    workbuddy_desktop: bool = False,
) -> Record:
    if bool(source) != bool(contract):
        raise ValueError("Specify both --source and --contract")
    rule = None
    if source and contract:
        candidate = (root / source).resolve()
        if (
            not candidate.is_relative_to(root)
            or candidate.suffix not in (".py", ".json")
            or not candidate.is_file()
            or not re.fullmatch(r"[a-zA-Z0-9_./-]+", source)
            or ".." in Path(source).parts
        ):
            raise ValueError("Choose a project-relative .py or state model .json file")
        source = candidate.relative_to(root).as_posix()
        if candidate.suffix == ".json":
            if candidate == contract.resolve() or contract.stat().st_size > 500000:
                raise ValueError("Choose a separate, reviewed JSON model below 500 KB")
            rule = {"criterion": "状态模型一致性", "machine": validate(read(contract))}
        else:
            rule = Contract.model_validate_json(contract.read_bytes()).model_dump()
    state = state_dir(root)
    policy = {
        "root": str(root),
        "agents": agents,
        "source": source,
        "rule": rule,
        "feedback": feedback,
    }
    if workbuddy_desktop:
        if agents != ["workbuddy"]:
            raise ValueError("Desktop probe requires WorkBuddy only")
        policy["workbuddy_desktop"] = True
        if feedback:
            policy["post_edit"] = True
    if review_plan is not None:
        if source or contract:
            raise ValueError("Choose a review plan or a predicate")
        checked_plan(root, review_plan)
        policy["review_plan"] = review_plan
    generation = state / "generation.json"
    if generation.exists():
        policy["generation"] = read(generation)["id"]
    identifier = digest(policy)
    updates = {}
    for agent in agents:
        path = config_path(root, agent, policy)
        data = read(path) if path.exists() else {}
        hooks = data.setdefault("hooks", {})
        if not isinstance(hooks, dict):
            raise ValueError("Unsupported hooks configuration")
        for event, entry in hook_entries(agent, policy).items():
            group = hooks.setdefault(event, [])
            if not isinstance(group, list):
                raise ValueError(f"Unsupported {event} configuration")
            if entry not in group:
                if any("testos_cli.agent_hook" in json.dumps(item) for item in group):
                    raise ValueError("Disconnect the previous TestOS hook first")
                group.append(entry)
        updates[agent] = data
    if apply:
        state.mkdir(exist_ok=True)
        if (state / "policy.json").exists() and read(state / "policy.json") != policy:
            raise ValueError("Disconnect the previous TestOS hook first")
        write(state / "policy.json", json.dumps(policy, indent=2))
        for agent, data in updates.items():
            path = config_path(root, agent, policy)
            path.parent.mkdir(exist_ok=True)
            write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return {
        "applied": apply,
        "root": str(root),
        "feedback": feedback,
        "source": source,
        "events": {a: list(hook_entries(a, policy)) for a in agents},
        "configs": [config_file(a, policy) for a in agents],
        "commands": [command(a, identifier) for a in agents],
    }


def registered(root: Path, policy: Record) -> bool:
    for agent in policy["agents"]:
        path = config_path(root, agent, policy)
        if not path.exists():
            return False
        hooks = read(path).get("hooks", {})
        for event, entry in hook_entries(agent, policy).items():
            group = hooks.get(event, [])
            if not isinstance(group, list) or group.count(entry) != 1:
                return False
    return bool(policy["agents"])


def disconnect(root: Path) -> None:
    state = state_dir(root)
    policy = read(state / "policy.json")
    for agent in policy["agents"]:
        path = config_path(root, agent, policy)
        if not path.exists():
            continue
        data = read(path)
        hooks = data.get("hooks", {})
        changed = False
        for event, entry in hook_entries(agent, policy).items():
            group = hooks.get(event, [])
            if isinstance(group, list) and entry in group:
                group.remove(entry)
                changed = True
                if not group:
                    hooks.pop(event)
        if changed:
            if not hooks:
                data.pop("hooks")
            write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    write(state / "generation.json", json.dumps({"id": uuid4().hex}))
    (state / "policy.json").unlink()


def evaluate(root: Path, policy: Record, snapshot: Record) -> Record:
    bad = [c for c in snapshot["checks"] if c["status"] == "INVALID_SYNTAX"]
    unknown = [c for c in snapshot["checks"] if c["status"] != "VALID_SYNTAX"]
    outcome = "BLOCK" if bad else "INCONCLUSIVE" if unknown else "CHECKED"
    result: Record = {"syntax_errors": bad, "unchecked": unknown, "gate": outcome}
    if policy.get("review_plan"):
        review = review_latest(root, policy["review_plan"])
        result.update(review)
        if bad:
            result["gate"] = "BLOCK"
        elif unknown and result["gate"] == "PASS":
            result["gate"] = "INCONCLUSIVE"
    if policy.get("rule"):
        path = root / policy["source"]
        try:
            if path.resolve() != path or not path.is_file() or path.stat().st_size > 2000000:
                raise ValueError
            if "machine" in policy["rule"]:
                evidence = compare(policy["rule"]["machine"], read(path))
                evidence["criterion"] = policy["rule"]["criterion"]
            else:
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
            result["gap"] = "Unsupported input. Review the original contract."
    return result


def feedback_for(result: Record, agent: str) -> Record:
    if result["gate"] != "BLOCK":
        return {}
    samples = result.get("evidence", {}).get("counterexamples", [])
    # The continuation is a new agent prompt. Never interpolate repository text, paths or logs.
    reason = "TestOS independent check failed. "
    if "suite_plan" in result.get("evidence", {}):
        reason += (
            "A selected regression failed twice. Keep the original tests fixed. "
            "Review testos project and replay the approved scope after repair. "
        )
        ids = result["evidence"].get("failed_indices", [])
        if ids and all(type(i) is int and 1 <= i <= 12 for i in ids):
            reason += "Failed report rows: " + ", ".join(map(str, ids)) + ". "
    elif "runtime_plan" in result.get("evidence", {}):
        reason += (
            "The baseline assertion failed. Keep tests fixed. "
            "Preview testos mutate --revise-from with the original mutation plan ID, "
            "review and replay the new plan. "
        )
    elif "review_plan" in result.get("evidence", {}):
        reason += "Review pinned examples. Repeat approved checks after correction. "
        if samples and all(
            type(samples[0].get(k)) in (int, bool) for k in ("input", "expected", "actual")
        ):
            point = samples[0]
            reason += (
                f"Input {point['input']}: expected {point['expected']}, "
                f"observed {point['actual']}. "
            )
    elif "path" in result.get("evidence", {}):
        count = len(result["evidence"]["path"])
        reason += f"Model mismatch after {count} actions. See the recorded shortest path. "
    elif samples:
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
        if "path" in evidence and evidence.get("gate") == "BLOCK":
            route = " → ".join(evidence["path"]) or "初始状态"
            rows += f"<p>最短复现 · {html.escape(route)}</p>"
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
最近 20 次历史检查 · 当前代码是否仍匹配请运行 testos agent-status · 不代表完整发布验收。
"""
        + "".join(blocks)
        + "</html>",
    )


def capture(root: Path, policy: Record) -> tuple[Record, Record]:
    """Bind the check to Git changes, the pinned source and the actual review result."""
    snapshot = inspect_changes(root)
    ignored = {config_file(a, policy) for a in policy["agents"]}
    snapshot["checks"] = [c for c in snapshot["checks"] if c["file"] not in ignored]
    # A pinned source may be ignored by Git. Never deduplicate solely by git diff.
    source_hash = None
    if policy.get("source"):
        path = root / policy["source"]
        if (
            path.is_relative_to(root)
            and path.resolve() == path
            and path.is_file()
            and path.stat().st_size <= 2_000_000
        ):
            source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    result = evaluate(root, policy, snapshot)
    snapshot["snapshot"] = digest(
        {"project": snapshot["snapshot"], "source": source_hash, "verified": result}
    )
    return snapshot, result


def matches(last: Record, key: str, snapshot: Record, result: Record) -> bool:
    return (
        last.get("policy") == key
        and last.get("snapshot") == snapshot["snapshot"]
        and last.get("gate") == result["gate"]
        and last.get("evidence") == result.get("evidence")
    )


def receipt(state: Path, agent: str, key: str, check_id: str, duplicate: bool) -> None:
    if agent in FILES:
        write(
            state / f"event-{agent}.json",
            json.dumps(
                {
                    "policy": key,
                    "check_id": check_id,
                    "duplicate": duplicate,
                    "time": datetime.now(UTC).isoformat(),
                }
            ),
        )


def history_record(state: Path, identifier: object) -> Record | None:
    if not isinstance(identifier, str) or not re.fullmatch("[0-9a-f]{32}", identifier):
        return None
    records = list((state / "history").glob(f"*-{identifier}.json"))
    if len(records) != 1 or records[0].is_symlink():
        return None
    record = read(records[0])
    return record if record.get("check_id") == identifier else None


def intact(state: Path, last: Record) -> bool:
    if history_record(state, last.get("check_id")) != last:
        return False
    links = dict(last.get("pending_failures", {}))
    if last.get("failure_id"):
        links[last["agent"]] = last["failure_id"]
    for client, identifier in links.items():
        original = history_record(state, identifier)
        if (
            not original
            or original.get("gate") != "BLOCK"
            or original.get("agent") != client
            or original.get("policy") != last.get("policy")
            or original.get("failure_id") != identifier
        ):
            return False
    return True


def agent_status(root: Path) -> Record:
    """Return a scoped, read-only status. A prior verdict is never a fallback."""
    state = state_dir(root)
    info: Record = dict(
        connected=False,
        agents=[],
        running=(state / "running").exists(),
        status="DISCONNECTED",
        current_gate=None,
        events={},
    )
    path = state / "policy.json"
    if not path.exists():
        return info
    try:
        policy = read(path)
        key = digest(policy)
        if policy["root"] != str(root) or not registered(root, policy):
            return {**info, "status": "CONFIG_CHANGED"}
        info.update(connected=True, agents=policy["agents"], policy=key)
        if info["running"]:
            return {**info, "status": "RUNNING"}
        latest = state / "latest.json"
        if not latest.exists():
            return {**info, "status": "NO_CHECK"}
        last = read(latest)
        snap, result = capture(root, policy)
        if not matches(last, key, snap, result):
            return {**info, "status": "STALE"}
        if not intact(state, last):
            return {**info, "status": "UNAVAILABLE"}
        check_id = last["check_id"]
        for agent in policy["agents"]:
            event_file = state / f"event-{agent}.json"
            if event_file.exists():
                event = read(event_file)
                if event.get("policy") == key and event.get("check_id") == check_id:
                    info["events"][agent] = "DUPLICATE" if event.get("duplicate") else "CHECKED"
        if (
            (state / "running").exists()
            or read(latest) != last
            or read(path) != policy
            or not registered(root, policy)
        ):
            return {**info, "status": "CHANGED", "events": {}}
        return {
            **info,
            "status": "CURRENT",
            "current_gate": result["gate"],
            "check_id": check_id,
            "snapshot": snap["snapshot"],
            "failure_id": last.get("failure_id"),
            "feedback_requested": last.get("feedback_emitted", last.get("continuation_requested"))
            is True,
            "checked_at_event": last.get("checked_at_event")
            if last.get("checked_at_event") in ("manual", "Stop", "PostToolUse")
            else None,
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        return {**info, "status": "UNAVAILABLE", "events": {}}


def execute(
    root: Path, agent: str, identifier: str = "", active: bool = False, *, post_edit: bool = False
) -> tuple[Record, Record]:
    state = state_dir(root)
    policy = read(state / "policy.json")
    key = digest(policy)
    if (
        (post_edit and (agent != "workbuddy" or policy.get("post_edit") is not True))
        or not registered(root, policy)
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
        snapshot, result = capture(root, policy)
        latest = state / "latest.json"
        last = read(latest) if latest.exists() else {}
        valid_history = last.get("policy") == key and intact(state, last)
        same = valid_history and matches(last, key, snapshot, result)
        seen = set(last.get("seen_clients", [])) if same else set()
        if agent != "manual" and (agent in seen or "manual" in seen):
            receipt(state, agent, key, last["check_id"], True)
            return last, {}
        seen.add(agent)
        after, _ = capture(root, policy)
        if read(state / "policy.json") != policy or not registered(root, policy):
            raise ValueError("TestOS connection changed during verification")
        if after["snapshot"] != snapshot["snapshot"]:
            result = {"gate": "INCONCLUSIVE", "gap": "Files changed during verification."}
        check_id = uuid4().hex
        pending = dict(last.get("pending_failures", {})) if valid_history else {}
        new_failure = agent not in pending
        if agent != "manual":
            if result["gate"] == "BLOCK":
                pending.setdefault(agent, check_id)
            if agent in pending:
                result["failure_id"] = pending[agent]
                if result["gate"] in ("PASS", "CHECKED"):
                    del pending[agent]
        result.update(check_id=check_id, pending_failures=pending)
        now = datetime.now(UTC)
        result.update(
            agent=agent,
            seen_clients=sorted(seen),
            policy=key,
            snapshot=snapshot["snapshot"],
            time=now.isoformat(),
            base=snapshot["base"],
        )
        reply = {}
        if (
            agent != "manual"
            and new_failure
            and not active
            and policy["feedback"]
            and result["gate"] == "BLOCK"
        ):
            reply = feedback_for(result, agent)
            reply["reason"] += f" TestOS check ID: {check_id}."
        result["checked_at_event"] = (
            "PostToolUse" if post_edit else ("manual" if agent == "manual" else "Stop")
        )
        result["continuation_requested"] = bool(reply) and not post_edit
        result["feedback_emitted"] = bool(reply)
        if post_edit:
            # Append to the tool result while the model is still working. Never
            # replace the tool output or ask the client for another turn here.
            if reply:
                message = reply["reason"]
            elif result["gate"] == "PASS" and result.get("failure_id"):
                message = (
                    "TestOS recheck PASS for the pinned scope only. "
                    f"Original failure: {result['failure_id']}. TestOS check ID: {check_id}."
                )
            else:
                message = ""
            reply = (
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": message,
                    }
                }
                if message
                else {}
            )
        history = state / "history"
        history.mkdir(exist_ok=True)
        data = json.dumps(result, ensure_ascii=False, indent=2)
        write(history / (now.strftime("%Y%m%dT%H%M%S%f") + "-" + check_id + ".json"), data)
        write(latest, data)
        receipt(state, agent, key, check_id, False)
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
            or event.get("hook_event_name") not in ("Stop", "PostToolUse")
            or agent not in FILES
        ):
            raise ValueError
        post_edit = event["hook_event_name"] == "PostToolUse"
        if post_edit and (agent != "workbuddy" or event.get("tool_name") not in EDIT_TOOLS):
            raise ValueError
        root = repository(Path(event.get("cwd") or os.getcwd()))
        _, reply = execute(
            root,
            agent,
            identifier,
            event.get("stop_hook_active", False) is not False,
            post_edit=post_edit,
        )
        print(json.dumps(reply))
    except (OSError, TypeError, ValueError, KeyError, subprocess.SubprocessError, RuntimeError):
        print("TestOS: verification unavailable. Run testos agent-check locally.", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
