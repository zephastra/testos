"""Read-only queue depth and partition offsets on disposable loopback brokers."""

from __future__ import annotations

import base64
import http.client
import json
import socket
import struct
import time
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import quote
from uuid import uuid4

import typer
from pydantic import Field, model_validator

from . import redis_reader
from .capability_catalog import registry
from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint
from .state_check import ERRORS, Strict

Mode = Literal["rabbitmq", "kafka"]
Row = dict[str, Any]
IDENT = r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}$"


class Profile(Strict):
    mode: Mode
    port: int = Field(ge=1024, le=65535)
    name: str = Field(pattern=IDENT)
    user: str | None = Field(default=None, pattern=IDENT)
    password_file: str | None = None
    vhost: str | None = Field(default=None, pattern=r"^(/|[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63})$")
    max_ready: int | None = Field(default=None, ge=0, le=10**9)
    max_unacked: int | None = Field(default=None, ge=0, le=10**9)
    min_consumers: int | None = Field(default=None, ge=0, le=100000)
    partition: int | None = Field(default=None, ge=0, le=100000)
    group: str | None = Field(default=None, pattern=IDENT)
    max_lag: int | None = Field(default=None, ge=0, le=10**12)
    min_end_offset: int | None = Field(default=None, ge=0, le=2**63 - 1)

    @model_validator(mode="after")
    def rules(self) -> Self:
        rabbit = (
            self.user,
            self.password_file,
            self.vhost,
            self.max_ready,
            self.max_unacked,
            self.min_consumers,
        )
        kafka = (self.partition, self.group, self.max_lag, self.min_end_offset)
        if self.mode == "rabbitmq":
            if None in rabbit or self.user == "guest" or any(x is not None for x in kafka):
                raise ValueError("Incomplete or mixed RabbitMQ profile")
        elif (
            any(x is not None for x in rabbit)
            or self.partition is None
            or ((self.group is None) != (self.max_lag is None))
            or (self.min_end_offset is None and self.max_lag is None)
        ):
            raise ValueError("Incomplete or mixed Kafka profile")
        return self


def location(root: Path, mode: Mode) -> Path:
    if mode not in ("rabbitmq", "kafka"):
        raise ValueError("Unknown broker")
    path = home(root) / "broker" / (mode + ".json")
    if path.resolve() != path or path.is_relative_to(root.resolve()):
        raise ValueError("Keep profiles outside project")
    return path


def configured(root: Path, mode: Mode) -> Profile:
    data = read(location(root, mode))
    cfg = Profile.model_validate(data["config"])
    if data["project"] != str(root.resolve()) or cfg.mode != mode:
        raise ValueError("Wrong profile")
    if cfg.password_file is not None:
        redis_reader.validate_file(root, Path(cfg.password_file))
    return cfg


def present(root: Path, mode: Mode) -> bool:
    try:
        configured(root, mode)
        return True
    except ERRORS:
        return False


def setup_broker(profile: Path, connection: Path | None = None) -> None:
    """Bind one private RabbitMQ or Kafka profile. Does not contact the broker."""
    from .connection import operator

    try:
        root = operator(connection).bound_project()
        if profile.resolve().is_relative_to(root):
            raise ValueError("Keep profile outside project")
        cfg = Profile.model_validate(read(profile.absolute()))
        if cfg.password_file is not None:
            redis_reader.validate_file(root, Path(cfg.password_file))
        path = location(root, cfg.mode)
        typer.echo(json.dumps(cfg.model_dump(exclude_none=True, exclude={"password_file", "user"})))
        typer.confirm("绑定本机隔离服务的只读配置并替换原配置？", default=False, abort=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(uuid4().hex + ".tmp")
        write(tmp, dict(project=str(root), config=cfg.model_dump()))
        tmp.replace(path)
    except ERRORS as exc:
        raise typer.BadParameter("Check the external profile and local connection.") from exc


def rabbitmq(root: Path, cfg: Profile) -> Row:
    if not cfg.password_file or not cfg.vhost:
        raise ValueError("Missing credential")
    path = Path(cfg.password_file)
    redis_reader.validate_file(root, path)
    pwd = path.read_text(encoding="utf8").rstrip("\n")
    if not pwd or any(ch in pwd for ch in "\r\n\0"):
        raise ValueError("Invalid credential")
    auth = base64.b64encode(f"{cfg.user}:{pwd}".encode()).decode()
    client = http.client.HTTPConnection("127.0.0.1", cfg.port, timeout=2)
    try:
        uri = "/api/queues/" + quote(cfg.vhost, safe="") + "/" + cfg.name
        client.request("GET", uri, headers={"Authorization": "Basic " + auth})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Unavailable queue")
        body = response.read(65537)
        if len(body) > 65536:
            raise ValueError("Response over budget")
        data = json.loads(body)
        if not isinstance(data, dict) or data["name"] != cfg.name or data["vhost"] != cfg.vhost:
            raise ValueError("Different queue")
        return dict(
            ready=data["messages_ready"],
            unacked=data["messages_unacknowledged"],
            consumers=data["consumers"],
        )
    finally:
        client.close()


# Kafka single-broker ListOffsets v1 and OffsetFetch v2. No discovery, topic creation,
# subscriptions, record fetches, coordinator redirects, consumer commits or retries.
def string(value: str) -> bytes:
    raw = value.encode("ascii")
    return struct.pack(">h", len(raw)) + raw


def exchange(port: int, key: int, version: int, body: bytes, deadline: float) -> bytes:
    request = struct.pack(">hhi", key, version, key) + string("testos") + body

    def remaining() -> float:
        delta = deadline - time.monotonic()
        if delta <= 0:
            raise TimeoutError
        return delta

    with socket.create_connection(("127.0.0.1", port), timeout=remaining()) as stream:

        def take(count: int) -> bytes:
            result = bytearray()
            while len(result) < count:
                stream.settimeout(remaining())
                chunk = stream.recv(count - len(result))
                if not chunk:
                    raise ValueError("Incomplete reply")
                result.extend(chunk)
            return bytes(result)

        stream.sendall(struct.pack(">i", len(request)) + request)
        size = struct.unpack(">i", take(4))[0]
        if not 4 <= size <= 16384 or take(4) != struct.pack(">i", key):
            raise ValueError("Wrong reply")
        return take(size - 4)


def kafka(root: Path, cfg: Profile) -> Row:
    if cfg.partition is None:
        raise ValueError("Missing partition")
    prefix = struct.pack(">i", 1) + string(cfg.name) + struct.pack(">ii", 1, cfg.partition)
    deadline = time.monotonic() + 4

    def offset(timestamp: int) -> int:
        body = struct.pack(">i", -1) + prefix + struct.pack(">q", timestamp)
        reply = exchange(cfg.port, 2, 1, body, deadline)
        if not reply.startswith(prefix):
            raise ValueError("Different topic or partition")
        err, _, value = struct.unpack(">hqq", reply[len(prefix) :])
        if err or value < 0:
            raise ValueError("Unknown offset")
        return int(value)

    start = offset(-2)
    end = offset(-1)
    if end < start:
        raise ValueError("Offset reset")
    result = dict(start=start, end=end)
    if cfg.group:
        reply = exchange(cfg.port, 9, 2, string(cfg.group) + prefix, deadline)
        if not reply.startswith(prefix):
            raise ValueError("Different group response")
        raw = reply[len(prefix) :]
        committed, length = struct.unpack(">qh", raw[:10])
        if (
            length < -1
            or len(raw) != 14 + max(0, length)
            or raw[-4:] != bytes(4)
            or not start <= committed <= end
        ):
            raise ValueError("Missing or stale committed offset")
        result.update(committed=committed, lag=end - committed)
    return result


def bind(root: Path, mode: Mode) -> Row:
    cfg = configured(root, mode)
    name = mode + "_observer"
    from .observer_plugins import require

    require(root, name)
    spec = registry().spec(name)
    if not spec.installed or spec.version != "1":
        raise ValueError("Observer unavailable")
    return dict(
        profile=fingerprint(cfg.model_dump()),
        plugins={name: spec.version},
        limits=cfg.model_dump(
            include={"max_ready", "max_unacked", "min_consumers", "min_end_offset", "max_lag"},
            exclude_none=True,
        ),
    )


def proposal(root: Path, mode: Mode) -> tuple[Row, Row]:
    try:
        scope = bind(root, mode)
    except ERRORS:
        return dict(
            status="NEEDS_INPUT",
            objective=mode,
            execution="NOT_RUN",
            release="UNDECIDED",
            missing=["local_read_only_broker_profile_or_plugin"],
            next_step="Install the bundled observer and bind an external setup-broker profile.",
        ), {}
    return dict(
        status="DRAFT",
        scope=scope,
        objective=mode,
        execution="NOT_RUN",
        release="UNDECIDED",
        next_step="Ask the operator to review the local broker and limits.",
    ), dict(format="agent-plan/6", broker=mode)


def run(root: Path, mode: Mode, pin: Row) -> Row:
    cfg = configured(root, mode)
    if bind(root, mode) != pin or fingerprint(cfg.model_dump()) != pin["profile"]:
        raise ValueError("Broker changed")
    observe = registry().resolve(mode + "_observer", "observer")
    try:
        values = observe(root, cfg)
        if not isinstance(values, dict) or any(
            type(n) is not int or not 0 <= n <= 2**63 - 1 for n in values.values()
        ):
            raise ValueError("Missing counter")
        failed = [
            k
            for k, n in pin["limits"].items()
            if (
                values[k[4:]] > n
                if k.startswith("max_")
                else values["end" if k == "min_end_offset" else k[4:]] < n
            )
        ]
        return dict(
            gate="BLOCK" if failed else "PASS",
            observations=values,
            failed_limits=failed,
            reason="threshold_mismatch" if failed else "observed",
        )
    except (*ERRORS, struct.error, http.client.HTTPException):
        return dict(
            gate="INCONCLUSIVE", observations={}, failed_limits=[], reason="missing_broker_evidence"
        )
