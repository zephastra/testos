"""Operator-pinned, offline k6 and Node.js packages. Never run a downloaded installer."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

NAME = "k6.exe" if os.name == "nt" else "k6"
PACKAGE = Path(__file__).resolve().parents[2]
BUNDLED = PACKAGE / "resources" / "node-catalog.json"


def bundled() -> bool:
    return (PACKAGE / "modules/browsers").is_dir() and BUNDLED.is_file()


def node_selection() -> tuple[str | None, str | None]:
    if not os.getenv("TESTOS_NODE_CATALOG") and not bundled():
        return shutil.which("node"), None
    default = (
        Path(os.environ["LOCALAPPDATA"]) / "TestOS"
        if os.name == "nt" and (Path(__file__).parents[1] / "browsers").exists()
        else Path.home() / ".testos"
    )
    info = packages(default / "engines" / "k6", {"engine": "node", "action": "engine_list"})
    if not info.get("active"):
        return shutil.which("node"), None
    if not info.get("executable"):
        raise ValueError("Active Node.js checksum mismatch")
    pin = next(v["sha"] for v in info["versions"] if v["version"] == info["active"])
    return str(info["executable"]), pin


def selected_node() -> str | None:
    return node_selection()[0]


def digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid engine file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_version(binary: Path, version: str) -> None:
    node = binary.stem == "node"
    result = subprocess.run(
        [binary, "--version" if node else "version"],
        check=True,
        timeout=10,
        cwd=binary.parent,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    prefix = "v" if node else r"k6(?:\.exe)? v"
    if not re.match(prefix + re.escape(version) + r"(?:\s|$)", result.stdout):
        raise ValueError("Version probe failed")


def packages(base: Path, req: dict[str, Any]) -> dict[str, Any]:
    engine = req.get("engine", "k6")
    if engine not in ("node", "k6"):
        raise ValueError("Unsupported engine")
    if engine == "node":
        base = base.parent / "node"
    config = os.getenv(f"TESTOS_{engine.upper()}_CATALOG")
    system = bool(shutil.which(engine)) or (
        engine == "k6" and bool(os.getenv("K6_BIN")) and Path(os.environ["K6_BIN"]).is_file()
    )
    if not config and engine == "node" and bundled():
        config = str(BUNDLED)
    if not config:
        return {"configured": False, "versions": [], "system": system}
    catalog = Path(config).resolve(strict=True)
    pins = json.loads(catalog.read_text(encoding="utf-8-sig"))
    if not isinstance(pins, dict) or not all(
        re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", k)
        and isinstance(v, str)
        and re.fullmatch("[a-f0-9]{64}", v)
        for k, v in pins.items()
    ):
        raise ValueError("Invalid engine catalog")
    base = Path(os.getenv(f"TESTOS_{engine.upper()}_HOME", str(base)))
    base.mkdir(exist_ok=True, parents=True)
    if base.is_symlink() or base.is_junction():
        raise ValueError("Invalid engine home")
    lock = base / "changing"
    lock.mkdir()
    try:
        info = manage(base, req, catalog, pins)
        return dict(info, system=system, bundled=engine == "node" and catalog == BUNDLED)
    finally:
        lock.rmdir()


def manage(base: Path, req: dict[str, Any], catalog: Path, pins: dict[str, str]) -> dict[str, Any]:
    name = NAME.replace("k6", req.get("engine", "k6"))
    state = base / "active.json"
    current = json.loads(state.read_text()) if state.exists() else {}
    active = current.get("active")
    previous = current.get("previous")
    action = req["action"]
    key = req.get("version")
    if action == "engine_rollback":
        key = previous
    if action != "engine_list":
        if not isinstance(key, str) or key not in pins:
            raise ValueError("Unknown version")
        if req.get("sha") != pins[key] or req.get("active") != active:
            raise ValueError("Refresh the engine catalog")
        target = base / key
        binary = target / name
        if target.is_symlink() or target.is_junction():
            raise ValueError("Invalid engine directory")
        if action == "engine_remove":
            if key == active:
                raise ValueError("Deactivate this version before removal")
            # A just-exited Windows process may briefly retain its image mapping.
            for attempt in range(6):
                if (
                    target.is_symlink()
                    or target.is_junction()
                    or list(target.iterdir()) != [binary]
                    or digest(binary) != pins[key]
                ):
                    raise ValueError("Unexpected engine contents")
                try:
                    binary.unlink()
                    break
                except PermissionError as exc:
                    if getattr(exc, "winerror", None) != 32:
                        raise
                    if attempt == 5:
                        raise ValueError("引擎仍在使用，请关闭相关进程后重试") from exc
                    time.sleep(0.1 * 2**attempt)
            target.rmdir()
            if previous == key:
                previous = None
        elif action == "engine_deactivate":
            if active != key:
                raise ValueError("Selection changed")
            active = previous = None
        elif action in ("engine_install", "engine_activate", "engine_rollback"):
            if action == "engine_install":
                if target.exists():
                    raise ValueError("Version already installed")
                source = catalog.parent / key / name
                if name == "node.exe" and catalog == BUNDLED:
                    source = PACKAGE / "runtime/Lib/playwright/driver/node.exe"
                with tempfile.TemporaryDirectory(dir=base) as tmp:
                    staged = Path(tmp) / name
                    shutil.copyfile(source, staged)
                    if digest(staged) != pins[key]:
                        raise ValueError("Engine checksum mismatch")
                    staged.chmod(0o755)
                    verify_version(staged, key)
                    target.mkdir()
                    staged.replace(binary)
            if digest(binary) != pins[key]:
                raise ValueError("Engine checksum mismatch")
            if action != "engine_install":
                verify_version(binary, key)
            if key != active:
                previous, active = active, key
        else:
            raise ValueError("Unknown engine operation")
        temp = base / (uuid4().hex + ".tmp")
        temp.write_text(json.dumps(dict(active=active, previous=previous)))
        temp.replace(state)
    rows = []
    for version, sha in pins.items():
        folder = base / version
        file = folder / name
        installed = file.is_file()
        valid = (
            installed
            and not folder.is_symlink()
            and not folder.is_junction()
            and not file.is_symlink()
            and digest(file) == sha
        )
        rows.append(dict(version=version, sha=sha, installed=installed, valid=valid))
    return dict(
        configured=True,
        versions=rows,
        active=active,
        previous=previous,
        executable=str(base / active / name)
        if isinstance(active, str) and any(r["version"] == active and r["valid"] for r in rows)
        else None,
    )
