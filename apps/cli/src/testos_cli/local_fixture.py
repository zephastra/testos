"""Exclusive leases and verified restoration of TestOS-created SQLite copies only."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import typer

from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]
WORKING = "working.sqlite"
MAX_BYTES = 64 * 1024**2


def regular(path: Path) -> None:
    if (
        path.resolve(strict=True) != path
        or not path.is_file()
        or path.stat().st_nlink != 1
        or path.stat().st_size > MAX_BYTES
    ):
        raise ValueError("Use a private regular file")


def contents(path: Path) -> bytes:
    regular(path)
    if any(Path(str(path) + suffix).exists() for suffix in ("-journal", "-wal", "-shm")):
        raise ValueError("Stop writers and use a closed rollback journal database")
    payload = path.read_bytes()
    if (
        len(payload) < 100
        or len(payload) > MAX_BYTES
        or payload[:16] != b"SQLite format 3\x00"
        or payload[18:20] != b"\x01\x01"
    ):
        raise ValueError("Unsupported SQLite format")
    return payload


def image_digest(payload: bytes) -> str:
    # SQLite backup updates the change counter, schema cookie and version header.
    # All data, schema pages, free pages and other header fields must match.
    return hashlib.sha256(
        payload[:24] + payload[28:40] + payload[44:92] + payload[100:]
    ).hexdigest()


def backup(seed: Path, work: Path) -> None:
    # Both names are constants in a managed directory. Never accept a destination argument
    # from a plan or an agent. mode=rw refuses to create a missing file.
    deadline = time.monotonic() + 5

    def bounded(status: int, remaining: int, total: int) -> None:
        if time.monotonic() > deadline:
            raise TimeoutError("Database is busy")

    with (
        closing(sqlite3.connect(seed.as_uri() + "?mode=ro", uri=True, timeout=1)) as source,
        closing(sqlite3.connect(work.as_uri() + "?mode=rw", uri=True, timeout=1)) as target,
    ):
        source.execute("PRAGMA trusted_schema=OFF")
        target.execute("PRAGMA trusted_schema=OFF")
        source.backup(target, pages=128, progress=bounded, sleep=0.05)


def identity(path: Path) -> list[int]:
    regular(path)
    stat = path.stat()
    return [stat.st_dev, stat.st_ino]


def create(root: Path, source: Path, approved: str) -> Record:
    source = source.absolute()
    payload = contents(source)
    scope = dict(
        format="sqlite-copy/1",
        project=fingerprint(str(root.resolve())),
        origin=fingerprint(str(source)),
        seed=hashlib.sha256(payload).hexdigest(),
        image=image_digest(payload),
        bytes=len(payload),
        sqlite=sqlite3.sqlite_version,
    )
    digest = fingerprint(scope)
    if not approved:
        return dict(
            status="PREVIEW",
            digest=digest,
            source=str(source),
            bytes=len(payload),
            effect="Make two private copies of this disposable public database. No source writes.",
        )
    if digest != approved:
        raise ValueError("Seed or project changed")
    directory = home(root) / "fixtures"
    directory.mkdir(parents=True, exist_ok=True)
    if directory.resolve() != directory:
        raise ValueError("Unexpected fixture directory")
    key = uuid4().hex
    folder = directory / key
    folder.mkdir(mode=0o700)
    for name in ("seed.sqlite", WORKING):
        with (folder / name).open("xb") as f:
            f.write(payload)
    (folder / "lease.sqlite").touch(exist_ok=False)
    manifest = dict(
        scope=scope,
        id=key,
        work=identity(folder / WORKING),
        lease=identity(folder / "lease.sqlite"),
    )
    with (folder / "manifest.json").open("x", encoding="utf8") as stream:
        json.dump(manifest, stream)
    return dict(
        status="CREATED",
        fixture=key,
        application_database=str(folder / WORKING),
        binding=fingerprint(manifest),
        next="Point an isolated test service at this copy.",
    )


@contextmanager
def lease(path: Path) -> Iterator[None]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        yield


class Fixture:
    def __init__(self, root: Path, key: str):
        if not re.fullmatch("[a-f0-9]{32}", key):
            raise ValueError("Unknown fixture")
        self.root = root
        self.folder = home(root) / "fixtures" / key
        self.seed = self.folder / "seed.sqlite"
        self.work = self.folder / WORKING
        self.lock = self.folder / "lease.sqlite"
        self.pending = self.folder / "needs-recovery"
        path = self.folder / "manifest.json"
        regular(path)
        if path.stat().st_size > 4096:
            raise ValueError("Invalid manifest")
        self.manifest: Record = json.loads(path.read_bytes())
        scope = self.manifest["scope"]
        if (
            scope["project"] != fingerprint(str(root.resolve()))
            or scope["format"] != "sqlite-copy/1"
            or scope["sqlite"] != sqlite3.sqlite_version
            or self.manifest["id"] != key
        ):
            raise ValueError("Fixture scope changed")
        self.binding = dict(id=key, sha=fingerprint(self.manifest))
        self.check()

    def check(self) -> None:
        if (
            identity(self.work) != self.manifest["work"]
            or identity(self.lock) != self.manifest["lease"]
            or hashlib.sha256(contents(self.seed)).hexdigest() != self.manifest["scope"]["seed"]
        ):
            raise ValueError("Fixture changed")

    def matches(self) -> bool:
        self.check()
        return image_digest(contents(self.work)) == str(self.manifest["scope"]["image"])

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        self.check()
        with lease(self.lock):
            yield

    def begin(self, rid: str) -> None:
        if self.pending.exists() or not self.matches():
            raise ValueError("Fixture must be recovered first")
        with self.pending.open("x", encoding="ascii") as stream:
            stream.write(rid)
            stream.flush()
            os.fsync(stream.fileno())

    def restore(self, *, keep_pending: bool = False) -> str:
        self.check()
        regular(self.pending)
        changed = not self.matches()
        if changed:
            backup(self.seed, self.work)
        if not self.matches():
            raise ValueError("Restore verification failed")
        if not keep_pending:
            self.pending.unlink()
        return "RESTORED" if changed else "UNCHANGED"

    def recover(self, approved: str) -> Record:
        with self.exclusive():
            self.check()
            pending = None
            if self.pending.exists():
                regular(self.pending)
                if self.pending.stat().st_size > 104:
                    raise ValueError("Invalid recovery marker")
                pending = self.pending.read_text(encoding="ascii")
            current = hashlib.sha256(contents(self.work)).hexdigest()
            scope = dict(fixture=self.binding, current=current, interrupted_run=pending)
            guard = None
            if pending and pending.startswith("linked:"):
                from .local_retest import read, write

                rid, _, checksum = pending[7:].partition(":")
                if not re.fullmatch("[a-f0-9]{32}", rid):
                    raise ValueError("Invalid linked run")
                guard = read(self.folder / (rid + ".guard.json"))
                if fingerprint(guard) != checksum:
                    raise ValueError("Recovery binding changed")
                scope["guard"] = guard
            digest = fingerprint(scope)
            if not approved:
                return dict(
                    status="PREVIEW",
                    digest=digest,
                    scope=scope,
                    effect=(
                        "Stop writers and restore the private batch, cache and files. "
                        "Recheck them and reset the SQLite copy."
                        if guard is not None
                        else "Reset this TestOS copy to its original snapshot."
                    ),
                )
            if digest != approved:
                raise ValueError("Recovery scope changed")
            if pending is None:
                self.pending.touch(exist_ok=False)
            if guard is not None:
                from . import correlation, state_check

                watch = guard["watch"]
                if watch is not None and not re.fullmatch("[A-Za-z0-9_-]{1,64}", watch):
                    raise ValueError("Invalid watched directory")
                if (
                    not guard["profiles"].get("queue")
                    or not correlation.baseline(self.root, guard["profiles"])
                    or fingerprint(state_check.snapshot(self.root / watch) if watch else {})
                    != guard["files"]
                ):
                    raise ValueError("Restore external state first")
            result = self.restore(keep_pending=guard is not None)
            if guard is not None:
                proof = self.folder / (rid + ".confirmed.json")
                if not proof.exists():
                    write(proof, scope)
                if read(proof) != scope:
                    raise ValueError("Changed confirmation")
                self.pending.unlink()
            return dict(status=result, approved=digest, scope=scope)


def fixture_copy(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option(""),
) -> None:
    """Preview or create a private working copy of a closed public SQLite fixture."""
    try:
        result = create(project, source, approve)
    except (OSError, ValueError) as exc:
        raise typer.BadParameter("Check the seed, project and reviewed digest") from exc
    typer.echo(json.dumps(result, indent=2))


def fixture_reset(
    fixture: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option(""),
) -> None:
    """Recover a TestOS-created fixture after a failed cleanup or interruption."""
    try:
        f = Fixture(project, fixture)
        result = f.recover(approve)
        if approve:
            with (f.folder / ("reset-" + uuid4().hex + ".json")).open(
                "x", encoding="utf8"
            ) as stream:
                json.dump(result, stream)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        ImportError,
        RuntimeError,
    ) as exc:
        raise typer.BadParameter("Check the fixture, active lease and recovery digest") from exc
    typer.echo(json.dumps(result, indent=2))
