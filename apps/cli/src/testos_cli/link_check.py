"""Read-only local MCP handshake. Never run a command taken from a snippet."""

import asyncio
import json
import tomllib
from pathlib import Path
from typing import Any

import typer

from . import agent_kit, agent_profiles, connection
from .local_fixture import regular
from .local_retest import read

REQUIRED = {"inspect_project", "inspect_test", "run_test", "test_result"}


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


async def probe(command: str, args: list[str]) -> set[str]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=command, args=args)
    async with asyncio.timeout(25):
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            return {t.name for t in (await client.list_tools()).tools}


def diagnose(link: connection.Connection, folder: Path, client: str = "") -> dict[str, Any]:
    expected = agent_profiles.server_spec(["agent-link-serve", str(link.root), link.pin])
    clients = [client] if client else list(connection.CLIENTS)
    checks = {name: matches(folder / connection.CLIENTS[name], name, expected) for name in clients}
    result: dict[str, Any] = dict(
        profiles=checks, handshake="NOT_RUN", client_session="NOT_RUN", execution="NOT_RUN"
    )
    if not all(checks.values()):
        return dict(result, status="PROFILE_MISMATCH")
    try:
        tools = asyncio.run(probe(**expected))
    except ImportError:
        return dict(result, status="MCP_MISSING")
    except (TimeoutError, OSError, RuntimeError, ExceptionGroup, ValueError):
        return dict(result, handshake="FAILED", status="START_FAILED")
    missing = sorted(REQUIRED - tools)
    return dict(
        result,
        handshake="OK",
        missing_tools=missing,
        tool_count=len(tools),
        status="TOOLS_MISSING" if missing else "READY",
    )


def check_connection(
    connection_dir: Path | None = typer.Option(None, "--connection"), client: str = ""
) -> None:
    """Validate generated profiles and list tools locally without using an approval or model."""
    client = client.lower()
    if client and client not in connection.CLIENTS:
        raise typer.BadParameter("Choose codex, workbuddy or openclaw")
    try:
        link = connection.operator(connection_dir)
        folder = connection.profile_folder(link)
        result = diagnose(link, folder, client)
    except agent_kit.ERRORS:
        result = dict(
            status="CHECK_SETUP", handshake="NOT_RUN", client_session="NOT_RUN", execution="NOT_RUN"
        )
    typer.echo(json.dumps(result))
    if result["status"] != "READY":
        raise typer.Exit(1)
