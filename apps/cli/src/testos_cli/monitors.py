"""Bounded, local-only observers. No client-supplied queries, messages or commands."""

import hashlib
import os
import socket
import time
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, Literal, Self, TypeGuard
from uuid import uuid4

import typer
from pydantic import Field, TypeAdapter, model_validator

from . import local_api, observer_plugins
from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint
from .state_check import ERRORS, Strict

Mode = Literal["websocket", "mongodb", "docker", "grpc"]
DEPENDENCIES: dict[Mode, str] = {
    "websocket": "wsproto",
    "mongodb": "pymongo",
    "docker": "docker",
    "grpc": "grpcio",
}
Row = dict[str, Any]
Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,47}$")]


def is_monitor(objective: str) -> TypeGuard[Mode]:
    return objective in DEPENDENCIES


class SocketProfile(Strict):
    mode: Literal["websocket"]
    port: int = Field(ge=1024, le=65535)
    path: str
    fields: dict[str, local_api.Kind]
    bounds: dict[str, local_api.Bound] = Field(default_factory=dict)

    connections: int = Field(default=1, ge=1, le=3)
    messages_per_connection: int = Field(default=1, ge=1, le=8)
    sequence_field: str | None = None

    def contract(self) -> local_api.Get:
        return local_api.Get(path=self.path, fields=self.fields, bounds=self.bounds)

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        self.contract()
        if self.sequence_field is not None and (
            "." in self.sequence_field
            or self.fields.get(self.sequence_field) != "integer"
            or self.connections * self.messages_per_connection < 2
        ):
            raise ValueError("Sequence checks require a declared integer and multiple messages")
        return self


class GrpcProfile(Strict):
    """One operator-reviewed unary read with a public synthetic wire payload."""

    mode: Literal["grpc"]
    port: int = Field(ge=1024, le=65535)
    method: str = Field(
        max_length=200,
        pattern=r"^/[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*/[A-Za-z_][A-Za-z0-9_]*$",
    )
    request_hex: str = Field(max_length=8192, pattern="^([0-9a-f]{2})*$")
    expected_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    deadline_ms: int = Field(ge=50, le=5000)
    isolated_read_only: bool

    @model_validator(mode="after")
    def reviewed(self) -> Self:
        if not self.isolated_read_only:
            raise ValueError("Only approved isolated read-only RPCs are supported")
        return self


class MongoProfile(Strict):
    mode: Literal["mongodb"]
    port: int = Field(ge=1024, le=65535)
    database: Name
    collection: Name
    expected_count: int = Field(ge=0, le=10000)

    @model_validator(mode="after")
    def public_only(self) -> Self:
        if (
            self.database.lower() in {"admin", "local", "config"}
            or self.collection.lower() == "system"
        ):
            raise ValueError("Use an isolated application collection")
        return self


class ContainerProfile(Strict):
    mode: Literal["docker"]
    container: str = Field(pattern="^[0-9a-f]{64}$")
    running: bool
    max_restarts: int = Field(ge=0, le=10000)
    health: Literal["healthy", "unhealthy", "starting"] | None = None
    oom_killed: bool | None = None
    exit_code: int | None = Field(default=None, ge=0, le=255)

    @model_validator(mode="after")
    def validate_exit(self) -> Self:
        if self.running and self.exit_code is not None:
            raise ValueError("Exit code only applies to an exited container")
        return self


Config = SocketProfile | MongoProfile | ContainerProfile | GrpcProfile
PROFILE: TypeAdapter[Config] = TypeAdapter(Annotated[Config, Field(discriminator="mode")])


def location(root: Path, mode: Mode) -> Path:
    if mode not in DEPENDENCIES:
        raise ValueError("Unsupported observer")
    path = home(root) / "monitors" / (mode + ".json")
    if path.resolve() != path or path.is_relative_to(root.resolve()):
        raise ValueError("Keep monitor profiles private")
    return path


def configured(root: Path, mode: Mode) -> Config:
    data = read(location(root, mode))
    config = PROFILE.validate_python(data["config"])
    if config.mode != mode or data["project"] != fingerprint(str(root.resolve())):
        raise ValueError("Wrong monitor profile")
    return config


def present(root: Path, mode: Mode) -> bool:
    try:
        configured(root, mode)
        return True
    except ERRORS:
        return False


def setup_monitor(profile: Path, connection: Path | None = None) -> None:
    """Bind a loopback WebSocket or unary gRPC read, disposable MongoDB or local container."""
    from .connection import operator

    try:
        root = operator(connection).bound_project()
        if profile.resolve().is_relative_to(root):
            raise ValueError("Use an external profile")
        config = PROFILE.validate_python(read(profile.absolute()))
        path = location(root, config.mode)
        typer.echo(config.model_dump_json(exclude_none=True))
        typer.confirm(
            "只绑定本机隔离环境，替换此观察器配置？不执行测试。", default=False, abort=True
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(uuid4().hex + ".tmp")
        write(tmp, dict(config=config.model_dump(), project=fingerprint(str(root.resolve()))))
        tmp.replace(path)
    except ERRORS as exc:
        raise typer.BadParameter("Review the external profile and connection.") from exc


def bind(root: Path, mode: Mode) -> Row:
    cfg = configured(root, mode)
    name = mode + "_observer"
    observer_plugins.require(root, name)
    return dict(
        profile=fingerprint(cfg.model_dump()),
        plugins={name: "1"},
        dependency=version(DEPENDENCIES[mode]),
        engine=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )


def proposal(root: Path, mode: Mode) -> tuple[Row, Row]:
    base: Row = dict(objective=mode, execution="NOT_RUN", release="UNDECIDED")
    try:
        scope = bind(root, mode)
    except (*ERRORS, ImportError):
        return dict(
            base,
            status="NEEDS_INPUT",
            missing=["active_observer_and_private_profile"],
            next_step="Run plugins doctor and setup-monitor with a reviewed external profile.",
        ), {}
    return dict(
        base, status="DRAFT", scope=scope, next_step="Review the configured local read and limits."
    ), dict(format="agent-plan/8", monitor=mode)


def stream_events(cfg: SocketProfile, deadline: float, budget: int) -> tuple[list[bytes], int]:
    from wsproto import ConnectionType, WSConnection, events

    host = f"127.0.0.1:{cfg.port}"
    protocol = WSConnection(ConnectionType.CLIENT)
    messages = []
    payload = bytearray()
    accepted = False
    remaining = deadline - time.monotonic()
    if remaining <= 0 or budget <= 0:
        raise ValueError("Observation budget exhausted")
    with socket.create_connection(("127.0.0.1", cfg.port), timeout=min(3, remaining)) as sock:
        sock.sendall(protocol.send(events.Request(host=host, target=cfg.path)))
        while budget and time.monotonic() < deadline:
            sock.settimeout(max(0.001, deadline - time.monotonic()))
            data = sock.recv(min(budget, 8192))
            if not data:
                break
            budget -= len(data)
            protocol.receive_data(data)
            for event in protocol.events():
                if isinstance(event, events.AcceptConnection):
                    accepted = True
                elif accepted and isinstance(event, events.TextMessage):
                    payload.extend(event.data.encode("utf8"))
                    if event.message_finished:
                        messages.append(bytes(payload))
                        payload.clear()
                        if len(messages) == cfg.messages_per_connection:
                            return messages, budget
                elif accepted and isinstance(event, events.Ping):
                    sock.sendall(protocol.send(event.response()))
                else:
                    raise ValueError("Unsupported or incomplete event")
    raise ValueError("No complete message within limits")


def websocket(cfg: SocketProfile) -> tuple[Row, list[str]]:
    deadline = time.monotonic() + 4
    budget = 65536
    fields = sorted(cfg.fields)
    previous = None
    errors = []
    count = 0
    contract = cfg.contract()
    for _ in range(cfg.connections):
        messages, budget = stream_events(cfg, deadline, budget)
        for payload in messages:
            count += 1
            prefix = f"event_{count}:" if cfg.connections * cfg.messages_per_connection > 1 else ""
            try:
                data = local_api.decode(payload)
            except (ValueError, RecursionError):
                errors.append(prefix + "json_object")
                continue
            for error in local_api.mismatches(contract, data, {}):
                rule, key = error.split(":", 1)
                errors.append(f"{prefix}{rule}:{fields.index(key) + 1}")
            if cfg.sequence_field:
                current = data.get(cfg.sequence_field)
                if type(current) is int:
                    if previous is not None and current != previous + 1:
                        errors.append(prefix + "sequence")
                    previous = current
    return dict(messages=count, fields=len(fields), connections=cfg.connections), errors


def grpc_unary(cfg: GrpcProfile) -> tuple[Row, list[str]]:
    import grpc

    with grpc.insecure_channel(
        f"127.0.0.1:{cfg.port}",
        options=(
            ("grpc.enable_http_proxy", 0),
            ("grpc.enable_retries", 0),
            ("grpc.max_send_message_length", 4096),
            ("grpc.max_receive_message_length", 65536),
        ),
    ) as channel:
        response = channel.unary_unary(cfg.method)(
            bytes.fromhex(cfg.request_hex), timeout=cfg.deadline_ms / 1000
        )
    if not isinstance(response, bytes):
        raise ValueError("Missing unary response")
    matched = hashlib.sha256(response).hexdigest() == cfg.expected_sha256
    return dict(response_bytes=len(response), matched=matched), [] if matched else [
        "response_digest"
    ]


def mongodb(cfg: MongoProfile) -> tuple[Row, list[str]]:
    from pymongo import MongoClient, timeout

    with (
        timeout(4),
        MongoClient[dict[str, Any]](
            "127.0.0.1",
            cfg.port,
            directConnection=True,
            serverSelectionTimeoutMS=2000,
            connectTimeoutMS=1500,
            socketTimeoutMS=2000,
            retryReads=False,
        ) as client,
    ):
        db = client[cfg.database]
        names = db.list_collection_names(filter={"name": cfg.collection, "type": "collection"})
        if names != [cfg.collection]:
            raise ValueError("Collection missing")
        count = db[cfg.collection].count_documents({}, limit=10001, maxTimeMS=1800)
        if db.list_collection_names(filter={"name": cfg.collection, "type": "collection"}) != names:
            raise ValueError("Collection changed")
    if type(count) is not int or not 0 <= count <= 10001:
        raise ValueError("Invalid count")
    return dict(count=count, capped=count == 10001), (
        [] if count == cfg.expected_count else ["count"]
    )


def docker(cfg: ContainerProfile) -> tuple[Row, list[str]]:
    from docker import APIClient

    endpoint = (
        "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
    )
    client = APIClient(base_url=endpoint, version="1.44", timeout=4)
    try:
        client.trust_env = False
        # Recent engines reject API 1.41. Retry only this read on older engines.
        deadline = time.monotonic() + 4
        for api in ("1.44", "1.41"):
            url = f"{client.base_url}/v{api}/containers/{cfg.container}/json"
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("Inspection budget exhausted")
            with client.get(url, stream=True, allow_redirects=False, timeout=remaining) as response:
                if api == "1.44" and response.status_code == 400:
                    continue
                if response.status_code != 200:
                    raise ValueError("Inspection unavailable")
                buf = bytearray()
                for chunk in response.iter_content(16384):
                    buf.extend(chunk)
                    if len(buf) > 1048576 or time.monotonic() > deadline:
                        raise ValueError("Container inspection exceeded its limits")
                return container_state(cfg, local_api.decode(bytes(buf)))
        raise ValueError("Inspection unavailable")
    finally:
        client.close()


def container_state(cfg: ContainerProfile, data: Row) -> tuple[Row, list[str]]:
    if data["Id"] != cfg.container:
        raise ValueError("Container changed")
    state = data["State"]
    running = state["Running"]
    restarts = data["RestartCount"]
    if type(running) is not bool or type(restarts) is not int or restarts < 0:
        raise ValueError("Missing state")
    observed = dict(running=running, restarts=restarts)
    failures = []
    if running != cfg.running:
        failures.append("running")
    if restarts > cfg.max_restarts:
        failures.append("restarts")
    if cfg.oom_killed is not None:
        oom = state["OOMKilled"]
        if type(oom) is not bool:
            raise ValueError("Missing memory state")
        observed.update(oom_killed=oom)
        if oom != cfg.oom_killed:
            failures.append("oom_killed")
    if cfg.exit_code is not None:
        code = state["ExitCode"]
        if type(code) is not int or state.get("Status") != "exited":
            raise ValueError("Missing exit evidence")
        observed.update(exit_code=code)
        if code != cfg.exit_code:
            failures.append("exit_code")
    if cfg.health:
        health = state["Health"]["Status"]
        if health not in {"healthy", "unhealthy", "starting"}:
            raise ValueError("Unknown health")
        observed.update(health=health)
        if health != cfg.health:
            failures.append("health")
    return observed, failures


def run(root: Path, mode: Mode, pin: Row) -> Row:
    from .capability_catalog import registry

    config = configured(root, mode)
    if bind(root, mode) != pin or fingerprint(config.model_dump()) != pin["profile"]:
        raise ValueError("Monitor changed")
    observe = registry().resolve(mode + "_observer", "observer")
    try:
        observations, failed = observe(config)
        if not observations or bind(root, mode) != pin:
            raise ValueError("Evidence incomplete")
    except Exception:
        # Protocol and dependency exceptions can include raw events or private daemon data.
        return dict(
            gate="INCONCLUSIVE", observations={}, failed_limits=[], reason="observation_unavailable"
        )
    return dict(
        gate="BLOCK" if failed else "PASS",
        observations=observations,
        failed_limits=failed,
        reason="contract_mismatch" if failed else "observed",
    )
