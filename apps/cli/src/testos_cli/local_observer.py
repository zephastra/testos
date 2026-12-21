"""Read-only observations for a disposable, explicitly selected local fixture."""

import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .project_scan import fingerprint

Record = dict[str, Any]
Identifier = Annotated[str, Field(pattern="^[A-Za-z][A-Za-z0-9_]{0,47}$")]


class Invariant(BaseModel):
    """An unchanged public count and, optionally, integer total. No SQL or row access."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    file: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}\.(db|sqlite|sqlite3)$")
    table: Identifier
    rows: int = Field(ge=0, le=1000000)
    column: Identifier | None = None
    total: int | None = None

    def model_post_init(self, context: Any) -> None:
        if (self.column is None) != (self.total is None) or self.table.lower().startswith(
            "sqlite_"
        ):
            raise ValueError("Provide a user table and both or neither of column and total")

    def identity(self, root: Path) -> Record:
        path = root.resolve(strict=True) / self.file
        if not path.is_file() or path.resolve(strict=True) != path:
            raise ValueError("Use a regular project file")
        stat = path.stat()
        if stat.st_nlink != 1 or stat.st_size > 64 * 1024**2:
            raise ValueError("Use a dedicated small SQLite file")
        return dict(file=stat.st_ino, device=stat.st_dev, sqlite=sqlite3.sqlite_version)

    def observe(
        self, root: Path, pinned: Record, *, key: str | None = None,
        collect_pairs: Callable[[list[tuple[int, int]]], None] | None = None,
    ) -> Record:
        path = root.resolve(strict=True) / self.file
        if self.identity(root) != pinned:
            raise ValueError("Database identity changed")
        with path.open("rb") as stream:
            if stream.read(16) != b"SQLite format 3\x00":
                raise ValueError("Unknown database")
            stream.seek(18)
            if stream.read(2) != b"\x01\x01":
                raise ValueError("Use an isolated rollback journal fixture")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            deadline = time.monotonic() + 2
            db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if not db.execute(
                "SELECT 1 FROM pragma_table_list WHERE schema='main' AND name=? AND type='table'",
                (self.table,),
            ).fetchone():
                raise ValueError("Expected an ordinary table")
            stats = "COUNT(*)"
            if self.column:
                columns = db.execute(
                    "SELECT name FROM pragma_table_xinfo(?) WHERE hidden=0", (self.table,)
                )
                if not any(name == self.column for (name,) in columns):
                    raise ValueError("Unknown column")
                stats += f',COALESCE(SUM("{self.column}"),0)'
                stats += f",COUNT(*) FILTER (WHERE typeof(\"{self.column}\") <> 'integer')"
            row = db.execute(f'SELECT {stats} FROM main."{self.table}"').fetchone()
            if self.column and row[2]:
                raise ValueError("Expected integer values only")
            keyed: Record = {}
            if key is not None:
                name = TypeAdapter(Identifier).validate_python(key, strict=True)
                columns = db.execute(
                    "SELECT name FROM pragma_table_xinfo(?) WHERE hidden=0", (self.table,)
                )
                if not self.column or row[0] > 10000 or not any(k == name for (k,) in columns):
                    raise ValueError("Expected a bounded keyed source")
                pairs = db.execute(
                    f'SELECT "{name}", "{self.column}" FROM main."{self.table}" ORDER BY "{name}"'
                ).fetchall()
                if (
                    any(type(k) is not int for k, _ in pairs)
                    or len({k for k, _ in pairs}) != row[0]
                ):
                    raise ValueError("Expected unique integer keys")
                keyed["keyed_sha"] = fingerprint(pairs)
                if collect_pairs is not None:
                    collect_pairs(pairs)
        if self.identity(root) != pinned:
            raise ValueError("Database changed during observation")
        ok = row[0] == self.rows and (not self.column or row[1] == self.total)
        return dict(
            at=datetime.now(UTC).isoformat(),
            rows=row[0],
            total=row[1] if self.column else None,
            matched=ok,
            **keyed,
        )


def resources(pid: int, created: float | None = None) -> Record:
    import psutil

    try:
        process = psutil.Process(pid)
        born = process.create_time()
        if created is not None and born != created:
            raise ValueError("Process identity changed")
        cpu = process.cpu_times()
        rss = process.memory_info().rss
        if not process.is_running():
            raise ValueError("Selected process has exited")
        return dict(
            at=datetime.now(UTC).isoformat(),
            created=born,
            cpu_seconds=cpu.user + cpu.system,
            resident_bytes=rss,
        )
    except psutil.Error as exc:
        raise ValueError("Selected process unavailable") from exc
