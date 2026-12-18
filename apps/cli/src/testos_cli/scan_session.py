"""Ephemeral scan coordination. Store counts and stages only, never paths or source."""

import json
import re
import time
from contextlib import contextmanager
from pathlib import Path


def paths(folder: Path, token: str):
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token):
        raise ValueError("Invalid scan id")
    base = folder / "scan-status"
    base.mkdir(exist_ok=True, parents=True)
    return base / (token + ".json"), base / (token + ".stop")


def poll(folder: Path, token: str, stop: bool):
    status, cancel = paths(folder, token)
    if stop and status.is_file():
        cancel.touch()
    try:
        return json.loads(status.read_text("utf8"))
    except (OSError, ValueError):
        return {}


@contextmanager
def session(folder: Path, token: str):
    if not token:
        yield None
        return
    status, cancel = paths(folder, token)
    last = 0.0
    phase = ""
    started = time.monotonic()

    def tick(stage, count, skipped=0):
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
