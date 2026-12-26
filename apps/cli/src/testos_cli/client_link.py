"""Operator-only, opt-in merge of a single TestOS stdio entry."""

import json
import os
import shutil
import tempfile
import tomllib
from pathlib import Path
from typing import Any

import typer

from . import agent_kit, agent_profiles, connection, link_check
from .local_fixture import regular
from .project_scan import fingerprint

Row = dict[str, Any]
MARK = "# TestOS managed MCP connection"
END = "# End TestOS connection"


def unique(items: list[tuple[str, Any]]) -> Row:
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Duplicate configuration keys")
    return data


def load(raw: bytes, client: str) -> tuple[Row, Row]:
    text = raw.decode("utf-8-sig")
    if client == "codex":
        data = tomllib.loads(text)
        return data, data.setdefault("mcp_servers", {})
    data = json.loads(text, object_pairs_hook=unique) if raw else {}
    if client == "openclaw":
        return data, data.setdefault("mcp", {}).setdefault("servers", {})
    return data, data.setdefault("mcpServers", {})


def snapshot(path: Path) -> bytes | None:
    if path.resolve() != path or not path.parent.is_dir():
        raise ValueError("Use a local, existing client folder")
    if not os.path.lexists(path):
        return None
    regular(path)
    if path.stat().st_size > 2**20:
        raise ValueError("Large configuration. Use manual import")
    return path.read_bytes()


def replace(path: Path, old: bytes | None, new: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(new)
    try:
        if snapshot(path) != old:
            raise ValueError("Concurrent edit")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def merge(path: Path, client: str, server: Row, apply: bool) -> str:
    old = snapshot(path)
    raw = old or b""
    data, servers = load(raw, client)
    if servers.get("testos") == server:
        return "CURRENT"
    record = path.with_name(path.name + ".testos-link")
    saved = snapshot(record)
    existing = "testos" in servers
    if existing and saved != fingerprint([client, servers["testos"]]).encode():
        return "CONFLICT"
    if saved is not None and not existing:
        return "CONFLICT"
    if not apply:
        return "SWITCH" if existing else "ADD"
    servers["testos"] = server
    if client == "codex":
        text = raw.decode("utf8")
        if existing:
            if text.count(MARK) != 1 or text.count(END) != 1:
                return "CONFLICT"
            head, tail = text.split(MARK)
            text = head + tail.split(END, 1)[1].lstrip("\r\n")
        block = "\n".join(
            [
                MARK,
                "[mcp_servers.testos]",
                *(
                    f"{key} = {json.dumps(value, ensure_ascii=False)}"
                    for key, value in server.items()
                ),
                END,
            ]
        )
        new = (text.rstrip("\r\n") + "\n" + block + "\n").encode()
    else:
        new = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    if len(new) > 2**20 or load(new, client)[0] != data:
        raise ValueError("Unsafe merge")
    replace(path, old, new)
    replace(record, saved, fingerprint([client, server]).encode())
    return "UPDATED"


def link_client(
    project: Path,
    client: str = "",
    config: Path | None = None,
    connection_dir: Path | None = typer.Option(None, "--connection"),
    apply: bool = False,
) -> None:
    """Preview an MCP connection. --apply installs it after a local handshake."""
    hints = [n for n in connection.CLIENTS if shutil.which(n) or (Path.home() / ("." + n)).is_dir()]
    if not client and len(hints) == 1:
        client = hints[0]
    if client not in connection.CLIENTS:
        typer.echo(json.dumps(dict(detected=hints, choose=list(connection.CLIENTS))))
        raise typer.BadParameter("Select --client")
    if not config:
        if client == "workbuddy":
            raise typer.BadParameter("Supply --config for your WorkBuddy MCP JSON or use setup")
        config = (
            Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
            if client == "codex"
            else Path.home() / ".openclaw" / "openclaw.json"
        )
    path = config.absolute()
    project = project.resolve()
    if not project.is_dir():
        raise typer.BadParameter("Select a project folder")
    root = connection.directory(connection_dir or connection.project_link(project))
    if (
        root.is_relative_to(project)
        or path.is_relative_to(project)
        or path.is_relative_to(root)
        or path.suffix.lower() != (".toml" if client == "codex" else ".json")
    ):
        raise typer.BadParameter(
            "Use a separate project, private connection and client configuration"
        )
    info: Row = dict(
        client=client,
        config=str(path),
        connection=str(root),
        project=str(project),
        handshake="NOT_RUN",
        execution="NOT_RUN",
        client_session="NOT_RUN",
    )
    try:
        if not root.exists():
            # Even a preview must catch conflicting or malformed client configuration.
            proposed = merge(path, client, {"preview": True}, False)
            if proposed == "CONFLICT":
                typer.echo(
                    json.dumps(
                        dict(
                            info,
                            status=proposed,
                            next_step="Review the existing testos entry manually",
                        )
                    )
                )
                raise typer.Exit(1)
            info.update(change=proposed)
            if apply:
                connection.start(root, project)
        if not root.exists():
            info.update(status="CREATE_LINK", next_step="Use --apply to create and check the link")
            snapshot(path)
        else:
            link = connection.operator(root)
            if link.project != project:
                raise ValueError("Different project")
            args = ["agent-link-serve", str(root), link.pin]
            spec = agent_profiles.server_spec(args)
            status = merge(path, client, spec, False)
            if status == "CONFLICT":
                info.update(status=status, next_step="Review the existing testos entry manually")
            elif apply or status == "CURRENT":
                folder = connection.profile_folder(link)
                if not folder.exists() and apply:
                    folder.mkdir(mode=0o700)
                    agent_profiles.profiles(folder, args)
                check = link_check.diagnose(link, folder, client)
                info.update(check)
                if check["status"] == "READY":
                    info.update(
                        status=merge(path, client, spec, apply),
                        next_step="Reload the client and call inspect_project",
                    )
                else:
                    info.update(next_step="Check the runtime and run setup with this connection")
            else:
                info.update(
                    status=status, next_step="Use --apply after checking project and config"
                )
    except (*agent_kit.ERRORS, AttributeError, RecursionError):
        info.update(
            status="CHECK_CONFIG", next_step="Check link, client file format and permissions"
        )
    typer.echo(json.dumps(info))
    if info["status"] not in {"CURRENT", "UPDATED", "CREATE_LINK", "ADD", "SWITCH"}:
        raise typer.Exit(1)
