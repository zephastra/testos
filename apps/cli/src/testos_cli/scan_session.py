"""Ephemeral scan coordination. Store counts and stages only, never paths or source."""

import json
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol


class Progress(Protocol):
    def __call__(self, stage: str, count: int, skipped: int = 0) -> None: ...


def paths(folder: Path, token: str) -> tuple[Path, Path]:
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token):
        raise ValueError("Invalid scan id")
    base = folder / "scan-status"
    base.mkdir(exist_ok=True, parents=True)
    return base / (token + ".json"), base / (token + ".stop")


def poll(folder: Path, token: str, stop: bool) -> dict[str, object]:
    status, cancel = paths(folder, token)
    if stop and status.is_file():
        cancel.touch()
    try:
        data = json.loads(status.read_text("utf8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


@contextmanager
def session(folder: Path, token: str | None) -> Iterator[Progress | None]:
    if not token:
        yield None
        return
    status, cancel = paths(folder, token)
    last = 0.0
    phase = ""
    started = time.monotonic()

    def tick(stage: str, count: int, skipped: int = 0) -> None:
        nonlocal last, phase
        now = time.monotonic()
        if phase == stage and now - last < 0.18:
            return
        if cancel.exists():
            raise ValueError("Scan cancelled")
        if now - started > 180:
            raise TimeoutError("Scan timeout · " + stage)
        phase, last = stage, now
        try:
            status.write_text(json.dumps(dict(stage=stage, count=count, skipped=skipped)), "utf8")
        except PermissionError:
            pass

    try:
        tick("files", 0)
        yield tick
        tick("complete", 0)
    finally:
        for path in (status, cancel):
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                pass
