"""Signed Windows alpha updates. This module has no MCP or remote HTTP entry point."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
import psutil
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from packaging.version import Version

VERSION = "0.2.0-alpha.3"
PUBLIC = "a2d732f935f82ff2a35931f06e9ba61bb2984c13bb0e0913aad175bb1128e477"
ALPHA = re.compile(r"0\.[0-9]{1,5}\.[0-9]{1,5}-alpha\.[1-9][0-9]{0,5}")
REPO = "zephastra/testos"
HOSTS = {
    "api.github.com",
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
Row = dict[str, Any]


def canonical(payload: Row) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def filename(version: str) -> str:
    if not ALPHA.fullmatch(version):
        raise ValueError("Invalid alpha version")
    return f"TestOS-{version}-windows-x64-setup.exe"


def asset(version: str, name: str) -> str:
    return f"https://github.com/{REPO}/releases/download/v{version}/{name}"


def verify(envelope: Row) -> Row:
    p: Row = envelope["payload"]
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(
        bytes.fromhex(envelope["signature"]), canonical(p)
    )
    if (
        set(p) != {"schema", "version", "size", "sha256", "channel", "platform", "notes"}
        or p["schema"] != 1
        or p["channel"] != "alpha"
        or p["platform"] != "windows-x64"
        or not ALPHA.fullmatch(p["version"])
        or type(p["size"]) is not int
        or not 1 <= p["size"] <= 1024**3
        or not re.fullmatch("[0-9a-f]{64}", p["sha256"])
        or not isinstance(p["notes"], str)
        or not 0 < len(p["notes"]) <= 4096
    ):
        raise ValueError("Invalid update manifest")
    return p


def fetch(url: str, limit: int, dest: Path | None = None) -> bytes:
    result = bytearray()
    # A desktop installer can exceed 200 MB. Still bound stalled connections separately.
    deadline = time.monotonic() + (3600 if dest else 30)
    headers = {"Accept-Encoding": "identity"}
    if url.startswith(f"https://api.github.com/repos/{REPO}/releases/assets/"):
        headers["Accept"] = "application/octet-stream"
    with httpx.Client(timeout=15, headers=headers) as client:
        target = httpx.URL(url)
        for _ in range(5):
            if (
                target.scheme != "https"
                or target.host not in HOSTS
                or target.userinfo
                or target.port not in (443, None)
            ):
                raise ValueError("Unexpected update location")
            with client.stream("GET", target) as response:
                if response.is_redirect:
                    target = target.join(response.headers["location"])
                    continue
                response.raise_for_status()
                size = 0
                with dest.open("xb") if dest else open(os.devnull, "wb") as output:
                    for block in response.iter_raw(131072):
                        size += len(block)
                        if size > limit:
                            raise ValueError("Update download exceeded size limit")
                        if time.monotonic() > deadline:
                            raise TimeoutError("Update transfer timed out")
                        if dest:
                            output.write(block)
                        else:
                            result.extend(block)
                return bytes(result)
    raise ValueError("Too many update redirects")


def asset_fallback(version: str, name: str, limit: int, dest: Path | None = None) -> bytes:
    """One alternate GitHub route after a transport error, with identical verification."""
    if not ALPHA.fullmatch(version) or name not in {"alpha.json", filename(version)}:
        raise ValueError("Unexpected asset")
    tag = "v" + version
    api = f"https://api.github.com/repos/{REPO}/releases"
    entry = json.loads(fetch(f"{api}/tags/{tag}", 2097152))
    if entry["tag_name"] != tag or entry["draft"] is not False or entry["prerelease"] is not True:
        raise ValueError("Unexpected release")
    [item] = [a for a in entry["assets"] if a["name"] == name]
    asset_id = item["id"]
    if type(asset_id) is not int or asset_id <= 0 or item["state"] != "uploaded":
        raise ValueError("Unexpected release asset")
    return fetch(f"{api}/assets/{asset_id}", limit, dest)


def latest() -> Row:
    releases = json.loads(
        fetch(f"https://api.github.com/repos/{REPO}/releases?per_page=30", 2097152)
    )
    versions = [
        r["tag_name"][1:]
        for r in releases
        if not r["draft"]
        and r["prerelease"]
        and r["tag_name"].startswith("v")
        and ALPHA.fullmatch(r["tag_name"][1:])
        and any(a["name"] == "alpha.json" for a in r["assets"])
    ]
    version = max(versions, key=Version)
    try:
        body = fetch(asset(version, "alpha.json"), 65536)
    except httpx.TransportError:
        body = asset_fallback(version, "alpha.json", 65536)
    envelope: Row = json.loads(body)
    if verify(envelope)["version"] != version:
        raise ValueError("Unexpected release version")
    return envelope


def check_file(path: Path, p: Row) -> None:
    if path.is_symlink() or path.stat().st_size != p["size"]:
        raise ValueError("Wrong installer size")
    with path.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != p["sha256"]:
            raise ValueError("Wrong installer digest")


def available(p: Row) -> bool:
    return Version(p["version"]) > Version(VERSION)


def download(cache: Path, p: Row) -> Path:
    if not available(p):
        raise ValueError("Only newer releases can be installed")
    target = cache / filename(p["version"])
    with tempfile.TemporaryDirectory(dir=cache) as stage:
        temp = Path(stage) / target.name
        try:
            fetch(asset(p["version"], target.name), p["size"], temp)
        except httpx.TransportError:
            # Discard the partial download. No unverified bytes are carried across requests.
            temp.unlink(missing_ok=True)
            asset_fallback(p["version"], target.name, p["size"], temp)
        check_file(temp, p)
        os.replace(temp, target)
    return target


def ensure_idle(base: Path, parent: int) -> None:
    if parent != os.getppid() or Path(psutil.Process(parent).exe()) != base / "TestOS.exe":
        raise ValueError("The local desktop must initiate an update")
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        if proc.pid in (os.getpid(), parent):
            continue
        path = proc.info["exe"]
        if (
            path
            and Path(path).is_relative_to(base.parent)
            and Path(path).stem.lower() in ("python", "testos", "testos-mcp", "testos-manage")
        ):
            raise RuntimeError("busy")


def save(file: Path, state: Row) -> None:
    with tempfile.TemporaryDirectory(dir=file.parent) as stage:
        temp = Path(stage) / "state"
        temp.write_bytes(canonical(state))
        os.replace(temp, file)


def update(req: Row, local: Path, base: Path) -> Row:
    cache = local / "TestOS" / "updates"
    cache.mkdir(parents=True, exist_ok=True)
    if cache.resolve() != cache:
        raise ValueError("Unexpected cache")
    file = cache / "preferences.json"
    state: Row = json.loads(file.read_bytes()) if file.exists() else {}
    managed = (
        base.parent == local / "Programs" / "TestOS"
        and bool(re.fullmatch("TestOS-Local-[0-9]+", base.name))
        and (base / ".testos-package").is_file()
        and (base.parent / "TestOS-Manage.exe").is_file()
    )
    action = req["action"]
    now = int(time.time())
    if action == "preferences":
        state.update(auto=req["auto"] is True, background=req["background"] is True)
        save(file, state)
    elif action == "defer":
        state["deferred"] = now + 86400
        save(file, state)
    elif action == "check" or (
        action == "startup"
        and managed
        and state.get("auto", True)
        and not 0 <= now - state.get("attempt", 0) < 86400
    ):
        state["attempt"] = now
        save(file, state)
        envelope = latest()
        p = verify(envelope)
        if state.get("release") and Version(p["version"]) < Version(
            verify(state["release"])["version"]
        ):
            raise ValueError("Stale manifest")
        state.update(release=envelope, checked=now, deferred=0)
        save(file, state)
        if managed and available(p) and state.get("background"):
            download(cache, p)
    release = verify(state["release"]) if state.get("release") else None
    offer = release if release and available(release) else None
    if action in ("download", "install", "rollback"):
        if not managed or base.resolve() != base:
            raise ValueError("Portable installation")
        if action != "rollback" and (not offer or req.get("version") != offer["version"]):
            raise ValueError("Check this release again")
        if action == "download" and offer:
            download(cache, offer)
        else:
            parent = int(req["parent"])
            if req.get("confirmed") is not True:
                raise ValueError("Confirm in the local desktop")
            ensure_idle(base, parent)
            if action == "install" and offer:
                program = cache / filename(offer["version"])
                check_file(program, offer)
                operation = "--upgrade"
            elif action == "rollback":
                program = base.parent / "TestOS-Manage.exe"
                operation = "--rollback"
            else:
                raise ValueError("Invalid update operation")
            if program.resolve() != program:
                raise ValueError("Unexpected program path")
            subprocess.Popen(
                [str(program), operation, str(parent)], cwd=base.parent, close_fds=True
            )
            return {"restart": True}
    ready = False
    if offer:
        target = cache / filename(offer["version"])
        if target.is_file():
            try:
                check_file(target, offer)
                ready = True
            except (OSError, ValueError):
                pass
    builds = []
    if managed:
        for folder in base.parent.glob("TestOS-Local-*"):
            if folder.resolve() != folder or not (folder / ".testos-package").is_file():
                continue
            marker = folder / "version.txt"
            builds.append(
                dict(
                    version=marker.read_text("ascii").strip() if marker.is_file() else folder.name,
                    active=folder == base,
                )
            )
    return dict(
        version=VERSION,
        managed=managed,
        builds=builds,
        auto=state.get("auto", True),
        background=state.get("background", False),
        checked=state.get("checked"),
        offer=offer,
        notify=bool(offer and now >= state.get("deferred", 0)),
        ready=ready,
    )


def main() -> None:
    try:
        result = update(
            json.load(sys.stdin),
            Path(os.environ["LOCALAPPDATA"]),
            Path(sys.executable).parent.parent,
        )
        print(json.dumps({"data": result}))
    except RuntimeError:
        print(json.dumps({"error": "busy"}))
    except (httpx.HTTPError, OSError):
        print(json.dumps({"error": "unavailable"}))
    except (InvalidSignature, ValueError, KeyError, TypeError, AttributeError, psutil.Error):
        print(json.dumps({"error": "unverified"}))


if __name__ == "__main__":
    main()
