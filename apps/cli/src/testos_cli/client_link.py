"""Operator-only, opt-in merge of a single TestOS stdio entry."""

import json
import os
import shutil
import tempfile
import tomllib
from pathlib import Path
from typing import Any

import typer

from . import agent_kit, connection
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


def sidecars(path: Path) -> tuple[Path, Path]:
    return path.with_name(path.name + ".testos-link"), path.with_name(path.name + ".testos-undo")


def commit(path: Path, changes: list[tuple[Path, bytes | None, bytes | None]]) -> None:
    done: list[tuple[Path, bytes | None, bytes | None]] = []

    def put(target: Path, before: bytes | None, after: bytes | None) -> None:
        if after is None:
            if snapshot(target) != before:
                raise ValueError("Concurrent edit")
            target.unlink(missing_ok=True)
        else:
            replace(target, before, after)

    try:
        for target, old, new in changes:
            if target.parent != path.parent:
                raise ValueError("Invalid target")
            put(target, old, new)
            done.append((target, old, new))
    except (ValueError, OSError):
        for target, old, new in reversed(done):
            put(target, new, old)
        raise


def can_restore(path: Path, client: str) -> bool:
    raw = snapshot(sidecars(path)[1])
    if not raw:
        return False
    entry = json.loads(raw, object_pairs_hook=unique)
    return isinstance(entry, dict) and entry.get("after") == fingerprint(
        [client, (snapshot(path) or b"").hex()]
    )


def restore(path: Path, client: str, server: Row) -> None:
    from .client_manager import spec_for

    record, undo = sidecars(path)
    raw = snapshot(path)
    saved = snapshot(record)
    backup = snapshot(undo)
    if not raw or not backup or saved != fingerprint([client, server]).encode():
        raise ValueError("Unmanaged configuration")
    entry = json.loads(backup, object_pairs_hook=unique)
    data, servers = load(raw, client)
    if entry["after"] != fingerprint([client, raw.hex()]) or servers.pop("testos") != server:
        raise ValueError("Configuration changed")
    previous = entry["previous"]
    marker = None
    if previous is not None:
        if spec_for(connection.directory(Path(previous["args"][-2]))) != previous:
            raise ValueError("Previous connection changed")
        servers["testos"] = previous
        marker = fingerprint([client, previous]).encode()
    content: bytes | None
    if client == "codex":
        text = raw.decode("utf8")
        if text.count(MARK) != 1 or text.count(END) != 1:
            raise ValueError("Managed block changed")
        prefix, suffix = text.split(MARK)
        content = (prefix.removesuffix("\n") + suffix.split(END, 1)[1].removeprefix("\n")).encode()
        if previous:
            content += block(previous)
        if load(content, client)[0] != data:
            raise ValueError("Unsafe restore")
    else:
        if not servers and entry["remove_servers"]:
            if client == "workbuddy":
                data.pop("mcpServers")
            else:
                data["mcp"].pop("servers")
                if not data["mcp"] and entry["remove_mcp"]:
                    data.pop("mcp")
        content = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    if entry["absent"]:
        if previous or (content.strip() if client == "codex" else data):
            raise ValueError("Cannot remove unrelated settings")
        content = None
    commit(path, [(undo, backup, None), (record, saved, marker), (path, raw, content)])


def block(server: Row) -> bytes:
    return "\n".join(
        [
            "",
            MARK,
            "[mcp_servers.testos]",
            *(f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in server.items()),
            END,
            "",
        ]
    ).encode()


def merge(path: Path, client: str, server: Row, apply: bool) -> str:
    old = snapshot(path)
    raw = old or b""
    data, servers = load(raw, client)
    if servers.get("testos") == server:
        return "CURRENT"
    record, undo = sidecars(path)
    saved = snapshot(record)
    existing = "testos" in servers
    if existing and saved != fingerprint([client, servers["testos"]]).encode():
        return "CONFLICT"
    if snapshot(undo) is not None and saved is None:
        return "CONFLICT"
    if saved is not None and not existing:
        return "CONFLICT"
    if not apply:
        return "SWITCH" if existing else "ADD"
    previous = servers.get("testos")
    original = json.loads(raw.decode("utf-8-sig")) if raw and client != "codex" else {}
    servers["testos"] = server
    if client == "codex":
        text = raw.decode("utf8")
        if existing:
            if text.count(MARK) != 1 or text.count(END) != 1:
                return "CONFLICT"
            head, tail = text.split(MARK)
            text = head.removesuffix("\n") + tail.split(END, 1)[1].removeprefix("\n")
        new = text.encode() + block(server)
    else:
        new = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    if len(new) > 2**20 or load(new, client)[0] != data:
        raise ValueError("Unsafe merge")
    backup = json.dumps(
        dict(
            after=fingerprint([client, new.hex()]),
            previous=previous,
            absent=old is None,
            remove_servers="mcpServers" not in original
            if client == "workbuddy"
            else "servers" not in original.get("mcp", {}),
            remove_mcp="mcp" not in original,
        )
    ).encode()
    commit(
        path,
        [
            (undo, snapshot(undo), backup),
            (record, saved, fingerprint([client, server]).encode()),
            (path, old, new),
        ],
    )
    return "UPDATED"


def link_client(
    project: Path,
    client: str = "",
    config: Path | None = None,
    connection_dir: Path | None = typer.Option(None, "--connection"),
    apply: bool = False,
    undo: bool = False,
) -> None:
    """Preview an MCP connection or --undo. Add --apply to confirm the change."""
    hints = [n for n in connection.CLIENTS if shutil.which(n) or (Path.home() / ("." + n)).is_dir()]
    if not client and len(hints) == 1:
        client = hints[0]
    if client not in connection.CLIENTS:
        typer.echo(json.dumps(dict(detected=hints, choose=list(connection.CLIENTS))))
        raise typer.BadParameter("Select --client")
    from .client_manager import manage

    info: Row = {}
    try:
        project = project.resolve(strict=True)
        info = manage(project, client, "preview", config=config, link_dir=connection_dir)
        if undo and not info["undo"]:
            raise ValueError("No matching backup")
        if apply or (not undo and info["status"] == "CURRENT"):
            status = info["status"]
            info = manage(
                project,
                client,
                "undo" if undo else "apply" if apply else "probe",
                info["digest"],
                config=config,
                link_dir=connection_dir,
            )
            if apply and status != "CURRENT" and info["status"] == "CURRENT":
                info["status"] = "UPDATED"
        elif undo:
            info["status"] = "UNDO_PREVIEW"
        elif not Path(info["connection"]).exists() and info["status"] != "CONFLICT":
            info.update(change=info["status"], status="CREATE_LINK")
        info["next_step"] = (
            "Reload the client and call inspect_project"
            if info["status"] in ("CURRENT", "UPDATED")
            else "Reload the client to finish undo"
            if info["status"] == "RESTORED"
            else "Review local settings before applying"
        )
    except (*agent_kit.ERRORS, AttributeError, RecursionError, IndexError):
        info.update(
            status="CHECK_CONFIG", next_step="Check link, client file format and permissions"
        )
    typer.echo(json.dumps(info))
    if info["status"] not in {
        "CURRENT",
        "UPDATED",
        "CREATE_LINK",
        "ADD",
        "SWITCH",
        "UNDO_PREVIEW",
        "RESTORED",
    }:
        raise typer.Exit(1)
