"""Read-only local MCP handshake. Never run a command taken from a snippet."""

import asyncio
import json
import tomllib
from pathlib import Path
from typing import Any

import typer

from . import agent_handoff, agent_kit, agent_profiles, connection
from .local_fixture import regular
from .local_retest import read

REQUIRED = set().union(*agent_handoff.TOOLS.values())


def matches(path: Path, client: str, server: dict[str, Any]) -> bool:
    try:
        regular(path)
        if path.stat().st_size > 65536:
            return False
        servers = {"testos": server}
        if client == "codex":
            return tomllib.loads(path.read_text("utf8")) == {"mcp_servers": servers}
        expected = (
            {"mcpServers": servers} if client == "workbuddy" else {"mcp": {"servers": servers}}
        )
        return read(path) == expected
    except (OSError, ValueError, RecursionError):
        return False


async def probe(command: str, args: list[str], env: dict[str, str] | None = None) -> set[str]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=command, args=args, env=env)
    async with asyncio.timeout(25):
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            return {t.name for t in (await client.list_tools()).tools}


def diagnose(
    link: connection.Connection, folder: Path, client: str = "", *, role: str = ""
) -> dict[str, Any]:
    args = ["agent-link-serve", str(link.root), link.pin]
    if role:
        scope = agent_handoff.binding(link, role)
        args.extend(["--role", role, "--scope", scope])
    expected = agent_profiles.server_spec(args)
    clients = [client] if client else list(connection.CLIENTS)
    checks = {name: matches(folder / connection.CLIENTS[name], name, expected) for name in clients}
    result: dict[str, Any] = dict(
        profiles=checks, handshake="NOT_RUN", client_session="NOT_RUN", execution="NOT_RUN"
    )
    if role:
        result["role"] = role
    if not all(checks.values()):
        return dict(result, status="PROFILE_MISMATCH")
    try:
        tools = asyncio.run(probe(**expected))
    except ImportError:
        return dict(result, status="MCP_MISSING")
    except (TimeoutError, OSError, RuntimeError, ExceptionGroup, ValueError):
        return dict(result, handshake="FAILED", status="START_FAILED")
    required = agent_handoff.TOOLS[role] if role else REQUIRED
    missing = sorted(required - tools)
    unexpected = sorted(tools - required) if role else []
    if role:
        agent_handoff.validate(link, role, scope)
    if not all(matches(folder / connection.CLIENTS[name], name, expected) for name in clients):
        return dict(result, status="PROFILE_CHANGED")
    return dict(
        result,
        handshake="OK",
        missing_tools=missing,
        unexpected_tool_count=len(unexpected),
        tool_count=len(tools),
        status="EXTRA_TOOLS" if unexpected else "TOOLS_MISSING" if missing else "READY",
    )


def check_connection(
    connection_dir: Path | None = typer.Option(None, "--connection"),
    client: str = "",
    project: Path | None = None,
    role: str = "",
    profiles: Path | None = None,
) -> None:
    """Validate generated profiles and list tools locally without using an approval or model."""
    client = client.lower()
    if client and client not in connection.CLIENTS:
        raise typer.BadParameter("Choose codex, workbuddy or openclaw")
    if bool(role) != bool(profiles) or (role and role not in agent_handoff.TOOLS):
        raise typer.BadParameter("Choose a handoff role and its generated --profiles directory")
    try:
        link = connection.selected(connection_dir, project)
        folder = connection.directory(profiles) if profiles else connection.profile_folder(link)
        result = diagnose(link, folder, client, role=role)
    except agent_kit.ERRORS:
        result = dict(
            status="CHECK_SETUP", handshake="NOT_RUN", client_session="NOT_RUN", execution="NOT_RUN"
        )
    typer.echo(json.dumps(result))
    if result["status"] != "READY":
        raise typer.Exit(1)
