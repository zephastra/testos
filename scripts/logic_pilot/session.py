"""One opt-in CLI call per command. No project, URL, credentials or reference in prompts."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from corpus import PROTOCOL, SKILL, TASKS


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def payload(directory, arm):
    items = {k: {"spec": v[0]} for k, v in TASKS.items()}
    msg = (
        "Direct answer. No tools. No files. Return exactly one JSON object. "
        "10 independent synthetic pure functions of integers a,b,c, EACH input from 0 to 12 "
        "inclusive. All results are integers. Each test is [a,b,c,expected_integer]. "
        "Use each exact key once. No commentary. "
    )
    if arm == "developer":
        msg += (
            "Implement each function and provide 3 distinct self-tests. Check your work. "
            'Format {"parts":{"expr":"...","tests":[[1,2,3,4],...]},...}. '
            "expr must be one Python return expression without the word return. Allowed "
            "a b c, integer literals, + - * // % (positive literal divisors only), "
            "comparisons, and or not, ternary if else, parentheses. No strings, "
            "function calls, indexing or other Python constructs. Return int, never bool. "
        )
    else:
        frozen = read(directory / "candidate.json")
        if digest(frozen) != read(directory / "freeze.json")["candidate"]:
            raise ValueError("Candidate changed")
        from measure import expression, rows
        from testos_cli.runtime_review import CHANGES

        for k in items:
            expr = expression(frozen[k]["expr"])
            if expr != frozen[k]["expr"] or any(op not in CHANGES for op in frozen[k]["gaps"]):
                raise ValueError("Noncanonical synthetic data")
            items[k].update(expr=expr, tests=rows(frozen[k]["tests"], 3))
        msg += (
            "Test the supplied Python expressions against their specs. Each key maps to "
            '4 distinct additional tests. Format {"parts":[[1,2,3,4],...],...}. '
            "Use exact expected values from requirements. Maximize defect detection. "
        )
        if arm == "skill":
            msg += SKILL
        if arm == "testos":
            msg += (
                "TestOS ran comparison mutations against the self-tests. The gaps field lists "
                "operator types with surviving mutations. Use them as coverage clues. "
                "Empty or missing evidence does not imply correctness. "
            )
            for k in items:
                items[k]["gaps"] = frozen[k]["gaps"]
    return msg + json.dumps(items, sort_keys=True)


def run(out, arm):
    if (out / "replay-info.json").exists():
        raise ValueError("Offline evidence directories cannot launch clients")
    exe = shutil.which("codex.exe")
    if not exe:
        raise RuntimeError("Codex CLI not available")
    version = subprocess.check_output([exe, "--version"], text=True, stderr=subprocess.DEVNULL)
    manifest = read(out / "protocol.json")
    if digest([TASKS, PROTOCOL, SKILL]) != manifest["seal"]:
        raise RuntimeError("Trial specification changed")
    prompt = payload(out, arm)
    if (out / f"{arm}.json").exists():
        raise FileExistsError(arm)
    for i in range(1, 7):
        slot = out / f"invocation-{i}"
        try:
            slot.mkdir()
        except FileExistsError:
            continue
        break
    else:
        raise RuntimeError("No remaining session slots")
    data = {
        "arm": arm,
        "cli": version.strip(),
        "prompt": digest(prompt),
        "usd": None,
        "usage": None,
        "status": "STARTED",
        "model": "CLI default",
    }
    write(slot / "request.json", data)
    args = [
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
        args += ["--disable", feature]
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as cwd:
            last = Path(cwd) / "answer.json"
            args += ["--output-last-message", str(last)]
            p = subprocess.run(
                [*args, "-"],
                input=prompt,
                cwd=cwd,
                timeout=360,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
            )
            answer = last.read_text(encoding="utf8") if last.exists() else ""
        events = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
        data["events"] = list(dict.fromkeys(e.get("type") for e in events))
        data["items"] = list(dict.fromkeys(e["item"].get("type") for e in events if e.get("item")))
        answers = []
        for event in events:
            if event.get("type") == "turn.completed":
                data["usage"] = event.get("usage")
            if event.get("type") == "item.completed":
                item = event["item"]
                if item.get("type") == "agent_message":
                    answers.append(item["text"])
        if answer:
            answers.append(answer)
        if p.returncode or not answers:
            # Only print coarse categories. Never persist raw CLI traces or session IDs.
            details = (p.stderr + p.stdout).lower()
            data["errors"] = [
                k
                for k in (
                    "model",
                    "unauthorized",
                    "network",
                    "not found",
                    "unexpected",
                    "config",
                    "rate limit",
                    "unknown feature",
                    "unsupported",
                    "not supported",
                    "quota",
                    "failed to connect",
                    "403",
                    "401",
                    "429",
                )
                if k in details
            ]
            raise RuntimeError("No completed response")
        reply = json.loads(
            answers[-1].strip().removeprefix("\x60\x60\x60json").removesuffix("\x60\x60\x60")
        )
        if set(reply) != set(TASKS):
            raise ValueError("Wrong task set")
        if any(
            k in str(data["items"]).lower()
            for k in (
                "command_execution",
                "tool_call",
                "file_change",
                "web_search",
                "commandexecution",
                "toolcall",
                "filechange",
                "websearch",
            )
        ):
            raise ValueError("Unexpected tool")
        write(out / f"{arm}.json", reply)
        data.update(status="RECEIVED", response=digest(reply))
    finally:
        data.update(seconds=round(time.monotonic() - start, 3))
        if data["status"] == "STARTED":
            data["status"] = "INCOMPLETE"
        write(slot / "result.json", data)
        print(slot.name, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("action", choices=["seal", "developer", *PROTOCOL["arms"]])
    parser.add_argument("--use-account", action="store_true")
    args = parser.parse_args()
    folder = args.directory.resolve()
    if args.action == "seal":
        folder.mkdir(parents=True, exist_ok=True)
        if any(folder.glob("invocation-*")) or (folder / "candidate.json").exists():
            raise ValueError("Use a fresh directory")
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if subprocess.check_output(
            ["git", "status", "--porcelain", "--", "packages", "apps/cli", "drivers"]
        ):
            raise RuntimeError("TestOS core differs from HEAD")
        write(
            folder / "protocol.json",
            {
                "head": head,
                "protocol": PROTOCOL,
                "seal": digest([TASKS, PROTOCOL, SKILL]),
                "time": time.time(),
            },
        )
    elif args.use_account:
        run(folder, args.action)
    else:
        parser.error("Explicit model permission required for each session")
