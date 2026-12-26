"""Exercise the packaged hook command only in isolated throwaway Git projects."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

package = Path(sys.argv[1]).resolve(strict=True)
python = package / "runtime/python.exe"


def verify(agent: str, root: Path) -> None:
    def request(action: str, **extra: Any) -> dict[str, Any]:
        req = dict(op="agent_link", action=action, root=str(root), agent=agent, feedback=True)
        response = subprocess.run(
            [python, "-I", "-S", "-B", "-X", "utf8", "resources/bridge.py"],
            input=json.dumps({**req, **extra}), text=True, encoding="utf8", capture_output=True,
            cwd=package, check=True, timeout=30,
        )
        data = json.loads(response.stdout)
        assert "error" not in data, data
        result = data["data"]
        assert isinstance(result, dict)
        return result

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", root, *args], capture_output=True, check=True)

    git("init")
    file = root / "sample.py"
    file.write_text("a = 1\n")
    git("add", "sample.py")
    git("-c", "user.email=local@example.invalid", "-c", "user.name=TestOS", "commit", "-m", "base")
    assert request("agent_status")["status"] == "DISCONNECTED"
    plan = request("agent_preview")
    config = root / plan["configs"][0]
    assert not config.exists()
    assert request("agent_apply", digest=plan["digest"])["status"] == "NO_CHECK"
    file.write_text("a =\n")
    for expected in ("BLOCK", "CHECKED"):
        args = plan["commands"][0]
        assert "testos_cli.agent_hook.py" in args
        event = json.dumps(dict(cwd=str(root), hook_event_name="Stop"))
        result = subprocess.run(
            args, shell=False, input=event, text=True, capture_output=True,
            cwd=root, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        info = request("agent_status")
        assert info["events"][agent] == "CHECKED", info
        assert info["current_gate"] == expected, info
        if expected == "BLOCK":
            first = info["check_id"]
            assert first in result.stdout
            file.write_text("a = 2\n")
        else:
            assert info["check_id"] != first
    assert request("agent_disconnect", policy=info["policy"])["status"] == "DISCONNECTED"
    assert "testos_cli.agent_hook" not in config.read_text()
    assert (root / ".git/testos-agent/latest.json").exists()
    print(agent, "isolated packaged protocol OK")


if os.name != "nt":
    raise SystemExit("Use the Windows package on Windows")
for name in ("codex", "workbuddy"):
    with tempfile.TemporaryDirectory() as directory:
        verify(name, Path(directory))
