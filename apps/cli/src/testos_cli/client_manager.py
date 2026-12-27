"""Local, operator-only MCP setup. Never execute commands read from user settings."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

from . import agent_profiles, client_link, connection, link_check
from .agent_relay import exclusive
from .project_scan import fingerprint

Row = dict[str, Any]


def default_file(client: str) -> Path:
    home = Path.home()
    if client == "codex":
        return Path(os.environ.get("CODEX_HOME", home / ".codex")) / "config.toml"
    if client == "workbuddy":
        return home / ".workbuddy" / "mcp.json"
    if client == "openclaw":
        return home / ".openclaw" / "openclaw.json"
    raise ValueError("Unknown client")


def detected(client: str) -> bool:
    return bool(shutil.which(client) or default_file(client).parent.is_dir())


def spec_for(root: Path) -> Row:
    link = connection.operator(root)
    link.bound_project()
    return agent_profiles.server_spec(["agent-link-serve", str(root), link.pin])


def digest_file(path: Path) -> str | None:
    raw = client_link.snapshot(path)
    return None if raw is None else hashlib.sha256(raw).hexdigest()


def describe(project: Path, client: str, root: Path, path: Path) -> Row:
    if (
        not project.is_dir()
        or root.is_relative_to(project)
        or path.is_relative_to(project)
        or path.is_relative_to(root)
    ):
        raise ValueError("Keep client settings outside the project")
    if path.suffix.lower() != (".toml" if client == "codex" else ".json"):
        raise ValueError("Wrong configuration type")
    current = root.exists()
    if current and connection.operator(root).bound_project() != project:
        raise ValueError("Project changed")
    spec = spec_for(root) if current else {"preview": True}
    status = client_link.merge(path, client, spec, False)
    marker, undo = client_link.sidecars(path)
    managed = client_link.snapshot(marker) == fingerprint([client, spec]).encode()
    if not current and status == "CURRENT":
        status = "CONFLICT"
    digest = fingerprint(
        [
            client,
            str(project),
            str(path),
            str(root),
            spec,
            status,
            *[digest_file(p) for p in (path, marker, undo)],
        ]
    )
    return dict(
        client=client,
        detected=detected(client),
        config=str(path),
        project=str(project),
        connection=str(root),
        status=status,
        digest=digest,
        undo=managed and status == "CURRENT" and client_link.can_restore(path, client),
        handshake="NOT_RUN",
        client_session="NOT_RUN",
        execution="NOT_RUN",
    )


def manage(
    project: Path,
    client: str,
    action: str,
    digest: str = "",
    *,
    config: Path | None = None,
    link_dir: Path | None = None,
) -> Row:
    if client not in connection.CLIENTS or action not in ("preview", "probe", "apply", "undo"):
        raise ValueError("Unknown operation")
    root = connection.directory(link_dir or connection.project_link(project))
    path = (config or default_file(client)).absolute()
    row = describe(project, client, root, path)
    if action == "preview" or row["status"] == "CONFLICT":
        return row
    if action == "probe" and row["status"] != "CURRENT":
        return row
    if action != "probe" and digest != row["digest"]:
        raise ValueError("Review changed configuration")
    if action == "undo":
        if not row["undo"]:
            raise ValueError("No matching backup")
        with exclusive(root, "client.lock"):
            if describe(project, client, root, path) != row:
                raise ValueError("Settings changed")
            client_link.restore(path, client, spec_for(root))
        return dict(row, status="RESTORED", undo=False)
    before = [digest_file(p) for p in (path, *client_link.sidecars(path))]
    if describe(project, client, root, path) != row:
        raise ValueError("Settings changed")
    if not root.exists():
        connection.start(root, project)
    link = connection.operator(root)
    if link.bound_project() != project:
        raise ValueError("Wrong project")
    with exclusive(root, "client.lock"):
        folder = connection.profile_folder(link)
        if not folder.exists() and action == "apply":
            folder.mkdir(mode=0o700)
            agent_profiles.profiles(folder, ["agent-link-serve", str(root), link.pin])
        probe = link_check.diagnose(link, folder, client)
        if before != [digest_file(p) for p in (path, *client_link.sidecars(path))]:
            raise ValueError("Client settings changed during handshake")
        if probe["status"] != "READY":
            return {**row, **probe}
        if action == "apply":
            if client_link.merge(path, client, spec_for(root), True) == "CONFLICT":
                raise ValueError("Configuration conflict")
        state = describe(project, client, root, path)
        return {**probe, **state, "handshake": "OK"}


def desktop(project: Path, req: Row) -> Row:
    action = req["action"]
    if action == "mcp_list":
        return dict(
            clients=[
                desktop(project, dict(action="mcp_preview", client=c)) for c in connection.CLIENTS
            ]
        )
    client = req["client"]
    path = default_file(client)
    if not path.parent.is_dir():
        return dict(client=client, status="NO_CONFIG_DIR", detected=detected(client))
    try:
        return manage(
            project.resolve(strict=True), client, action.removeprefix("mcp_"), req.get("digest", "")
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        RecursionError,
        IndexError,
    ):
        return dict(client=client, status="CHECK_CONFIG", detected=detected(client))
