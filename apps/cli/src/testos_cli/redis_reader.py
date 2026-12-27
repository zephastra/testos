"""Read one operator-bound key on a local disposable Redis server."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .local_fixture import regular

if TYPE_CHECKING:
    from .async_observation import Endpoint


def validate_file(root: Path, path: Path) -> None:
    if not path.is_absolute() or path.is_relative_to(root):
        raise ValueError("Use a private credential outside the project")
    regular(path)
    if not 1 <= path.stat().st_size <= 4096:
        raise ValueError("Invalid credential file")


@contextmanager
def connect(root: Path, cfg: Endpoint) -> Iterator[Callable[[], list[bytes] | bytes]]:
    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry

    path = Path(cfg.password_file)
    validate_file(root, path)
    password = path.read_text(encoding="utf8").rstrip("\r\n")
    if not password or any(c in password for c in "\r\n\0"):
        raise ValueError("Invalid credential")
    # A single attempt per sample. Neither consuming a message nor changing a key is supported.
    client: Any = redis.Redis(
        host="127.0.0.1",
        port=cfg.port,
        username=cfg.user,
        password=password,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
        retry=Retry(NoBackoff(), 0),
        lib_name=None,
        lib_version=None,
        protocol=2,
    )

    def sample() -> list[bytes] | bytes:
        try:
            if cfg.mode == "queue":
                entries: list[bytes] = client.lrange(cfg.key, 0, 129)
                if len(entries) > 129 or any(len(entry) > 1024 for entry in entries):
                    raise ValueError("Out of range")
                return entries
            value: bytes = client.getrange(cfg.key, 0, 128)
            if len(value) > 128:
                raise ValueError("Value too large")
            return value
        except redis.RedisError:
            raise ValueError("Observer unavailable") from None

    try:
        yield sample
    finally:
        client.close()
