"""Portable stdio snippets. Never read or overwrite a user's client configuration."""

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from .local_retest import write


def installed_launcher() -> Path | None:
    local = os.environ.get("LOCALAPPDATA")
    version = Path(sys.executable).absolute().parent.parent
    if not local or version.parent != Path(local) / "Programs" / "TestOS":
        return None
    path = version.parent / "TestOS-MCP.exe"
    if (
        re.fullmatch("TestOS-Local-[0-9]+", version.name)
        and (version / ".testos-package").is_file()
        and path.is_file()
        and path.resolve() == path
    ):
        return path
    return None


def server_spec(args: list[str]) -> dict[str, Any]:
    program = str(Path(sys.executable).absolute())
    if not Path(program).is_file() or Path(program).stem.lower() in {"pythonw", "pythonw3"}:
        raise ValueError("Use the TestOS Python interpreter with stdio")
    argv = ["-I", "-B", "-m", "testos_cli.main", *args]
    launcher = installed_launcher()
    if launcher and len(args) == 3 and args[0] == "agent-link-serve":
        program, argv = str(launcher), args[1:]
    return dict(command=program, args=argv)


def profiles(root: Path, args: list[str]) -> None:
    server = server_spec(args)
    program, argv = server["command"], server["args"]
    write(root / "workbuddy.json", dict(mcpServers=dict(testos=server)))
    write(root / "openclaw.json", dict(mcp=dict(servers=dict(testos=server))))
    with (root / "codex.toml").open("x", encoding="utf8") as out:
        out.write("[mcp_servers.testos]\n")
        out.write(f"command = {json.dumps(program, ensure_ascii=False)}\n")
        out.write(f"args = {json.dumps(argv, ensure_ascii=False)}\n")
