"""Portable stdio snippets. Never read or overwrite a user's client configuration."""

import json
import sys
from pathlib import Path

from .local_retest import write


def profiles(root: Path, args: list[str]) -> None:
    program = str(Path(sys.executable).absolute())
    if not Path(program).is_file() or Path(program).stem.lower() in {"pythonw", "pythonw3"}:
        raise ValueError("Use the TestOS Python interpreter with stdio")
    argv = ["-I", "-B", "-m", "testos_cli.main", *args]
    server = dict(command=program, args=argv)
    write(root / "workbuddy.json", dict(mcpServers=dict(testos=server)))
    write(root / "openclaw.json", dict(mcp=dict(servers=dict(testos=server))))
    with (root / "codex.toml").open("x", encoding="utf8") as out:
        out.write("[mcp_servers.testos]\n")
        out.write(f"command = {json.dumps(program, ensure_ascii=False)}\n")
        out.write(f"args = {json.dumps(argv, ensure_ascii=False)}\n")
