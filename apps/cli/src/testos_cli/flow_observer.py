"""Live, read-only observations of a disposable, operator-selected database."""

from __future__ import annotations

import os
import re
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import typer
from pydantic import Field

from . import relational_snapshot as sql
from .local_fixture import regular
from .local_retest import read, write
from .project_history import home
from .project_scan import fingerprint
from .state_check import ERRORS, LIMIT, Fields, Keys, Strict, snapshot

Row = dict[str, Any]
Engine = Literal["postgresql", "mysql"]


class Observer(Strict):
    project: str
    origin: str
    engine: Engine
    port: int = Field(ge=1024, le=65535)
    database: str = Field(pattern=r"^testos_[a-z0-9_]{1,48}$")
    user: str = Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")
    password_file: str
    tables: Fields = Field(min_length=1, max_length=32)

    def query(self) -> str:
        for name, columns in self.tables.items():
            if not columns or len(set(c.lower() for c in columns)) != len(columns):
                raise ValueError("Empty or ambiguous projection")
            for field in [name, *columns]:
                if len(sql.identifier(field)) > 48 or re.search(
                    "token|secret|password|cookie|authorization|credential|api_?key", field, re.I
                ):
                    raise ValueError("Select only public columns")
        if len({t.lower() for t in self.tables}) != len(self.tables):
            raise ValueError("Ambiguous table names")
        return sql.statement(
            self.engine,
            [f"{t}.{c}" for t, cols in self.tables.items() for c in cols],
            public_schema=True,
        )


def registered(root: Path) -> bool:
    return os.path.lexists(location(root) / "reader.json")


def configured(root: Path, origin: str | None = None) -> Observer:
    path = location(root) / "reader.json"
    if path.is_relative_to(root.resolve()):
        raise ValueError("Keep the observer outside the tested project")
    cfg = Observer.model_validate(read(path))
    if Path(cfg.project) != root.resolve() or (origin is not None and cfg.origin != origin):
        raise ValueError("Wrong project or origin")
    cfg.query()
    return cfg


def password(cfg: Observer) -> str:
    path = Path(cfg.password_file)
    if not path.is_absolute() or path.is_relative_to(Path(cfg.project)):
        raise ValueError("Use a private password file outside the project")
    regular(path)
    if path.stat().st_size > 4096:
        raise ValueError("Not a password file")
    value = path.read_text(encoding="utf8").rstrip("\r\n")
    if not value or any(c in value for c in "\r\n\0"):
        raise ValueError("One credential required")
    return value


def setup_observer(
    engine: str,
    port: int,
    database: str,
    user: str,
    password_file: Path = typer.Option(..., exists=True, dir_okay=False),
    column: list[str] = typer.Option(..., "--column"),
    connection_path: Path | None = typer.Option(None, "--connection"),
) -> None:
    """Bind a SELECT-only observer to the project of an existing loopback connection."""
    from .connection import operator

    try:
        link = operator(connection_path)
        target = read(link.root / "target.json")
        if target["connection"] != link.pin:
            raise ValueError("Rebuild the target binding")
        root = link.bound_project()
        tables: Fields = {}
        for item in column:
            table, name = item.split(".")
            tables.setdefault(table, []).append(name)
        cfg = Observer.model_validate(
            dict(
                project=str(root),
                origin=target["origin"],
                engine=engine,
                port=port,
                database=database,
                user=user,
                tables=tables,
                password_file=str(password_file.absolute()),
            )
        )
        cfg.query()
        typer.echo(f"项目 {root} · {cfg.origin} · {engine} 127.0.0.1:{port}/{database}")
        typer.echo(f"观察范围 {tables} · 将更新该项目共用的观察配置")
        typer.confirm("确认这是可恢复副本，允许只读核对并绑定？", default=False, abort=True)
        with exclusive(root):
            folder = location(root)
            if os.path.lexists(folder / "pending.json"):
                raise ValueError("Recovery pending")
            image = capture(cfg)
            temp = folder / (uuid4().hex + ".tmp")
            write(temp, cfg.model_dump())
            temp.replace(folder / "reader.json")
        typer.echo(f"已绑定 · 主键 {image.keys} · 未授权接口执行")
    except ERRORS as exc:
        raise typer.BadParameter(
            "核对本机连接、驱动、只读账号、主键、恢复状态和项目外的密码文件。"
        ) from exc


def open_reader(cfg: Observer) -> Any:
    secret = password(cfg)
    if cfg.engine == "postgresql":
        import psycopg

        return psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=cfg.port,
            dbname=cfg.database,
            user=cfg.user,
            password=secret,
            connect_timeout=4,
            autocommit=True,
            options="-c default_transaction_read_only=on -c statement_timeout=4000 "
            "-c search_path=pg_catalog,public -c timezone=UTC -c datestyle=ISO,YMD",
        )
    import pymysql

    return pymysql.connect(
        host="127.0.0.1",
        port=cfg.port,
        database=cfg.database,
        user=cfg.user,
        password=secret,
        charset="utf8mb4",
        connect_timeout=4,
        read_timeout=6,
        write_timeout=4,
        local_infile=False,
        autocommit=True,
    )


def transaction(cur: Any, cfg: Observer) -> str:
    if cfg.engine == "postgresql":
        cur.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cur.execute("""SELECT current_setting('server_version'), NOT
            (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)
            AND current_setting('transaction_read_only')='on'
            AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_class c
              JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid
              WHERE n.nspname='public' AND c.relkind IN ('r','p','v','f')
              AND (has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')
              OR has_any_column_privilege(c.oid,'INSERT,UPDATE')))
            FROM pg_catalog.pg_roles WHERE rolname=current_user""")
        version, safe = cur.fetchone()
        if not safe:
            raise ValueError("Dedicated read-only role required")
    else:
        cur.execute("SET SESSION max_execution_time=4000")
        cur.execute("SET SESSION time_zone='+00:00'")
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cur.execute("START TRANSACTION READ ONLY")
        cur.execute("SHOW GRANTS")
        grants = [row[0] for row in cur.fetchall()]
        if not grants or any(
            not re.match(r"^GRANT (USAGE|SELECT) ON ", g) or "WITH GRANT OPTION" in g
            for g in grants
        ):
            raise ValueError("Dedicated SELECT-only role required")
        cur.execute("SELECT VERSION()")
        version = cur.fetchone()[0]
    return str(version)


def metadata(cur: Any, cfg: Observer) -> tuple[Fields, Row]:
    keys: Fields = {}
    types: Row = {}
    pg = cfg.engine == "postgresql"
    schema = "public" if pg else cfg.database
    for table in sorted(cfg.tables):
        if pg:
            cur.execute(
                """SELECT c.relkind='r' AND NOT c.relrowsecurity AND NOT c.relhassubclass
                FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='public' AND c.relname=%s""",
                (table,),
            )
        else:
            cur.execute(
                """SELECT ENGINE='InnoDB' FROM information_schema.tables
                WHERE table_schema=DATABASE() AND table_name=%s""",
                (table,),
            )
        if not cur.fetchone()[0]:
            raise ValueError("Need ordinary transactional tables")
        cur.execute(
            """SELECT column_name,data_type FROM information_schema.columns
            WHERE table_schema=%s AND table_name=%s""",
            (schema, table),
        )
        columns = dict(cur.fetchall())
        types[table] = {name: columns[name] for name in cfg.tables[table]}
        if pg:
            cur.execute(
                """SELECT a.attname FROM pg_catalog.pg_index i
                 JOIN pg_catalog.pg_class c ON c.oid=i.indrelid
                 JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                 JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum,ord) ON true
                 JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.attnum
                 WHERE n.nspname='public' AND c.relname=%s AND i.indisprimary
                 AND k.ord<=i.indnkeyatts ORDER BY k.ord""",
                (table,),
            )
        else:
            cur.execute(
                """SELECT k.column_name FROM information_schema.key_column_usage k
            JOIN information_schema.table_constraints t
              ON t.table_schema=k.table_schema AND t.table_name=k.table_name
              AND t.constraint_name=k.constraint_name
            WHERE k.table_schema=%s AND k.table_name=%s AND t.constraint_type='PRIMARY KEY'
            ORDER BY k.ordinal_position""",
                (schema, table),
            )
        keys[table] = [r[0] for r in cur.fetchall()]
        if not keys[table] or not set(keys[table]) <= types[table].keys():
            raise ValueError("Include the complete primary key in the projection")
    return keys, types


@dataclass
class Image:
    schema: str
    rows: dict[str, Keys]
    values: dict[str, dict[tuple[object, ...], Row]]
    keys: Fields
    types: Row
    version: str

    def digest(self) -> str:
        return fingerprint([self.schema, {k: sorted(v.values()) for k, v in self.rows.items()}])


def capture(cfg: Observer) -> Image:
    query = cfg.query()
    try:
        with closing(open_reader(cfg)) as db, db.cursor() as cur:
            version = transaction(cur, cfg)
            keys, types = metadata(cur, cfg)
            cur.execute(
                "SELECT (" + query.removesuffix(";") + ")::text"
                if cfg.engine == "postgresql"
                else query
            )
            raw = cur.fetchone()[0]
            if not isinstance(raw, str) or len(raw.encode()) > LIMIT:
                raise ValueError("Invalid result")
            values: dict[str, dict[tuple[object, ...], Row]] = {}
            schema, _, rows = sql.parse(raw.encode(), keys, values, cfg.engine)
            if schema != fingerprint([cfg.engine, {t: sorted(c) for t, c in cfg.tables.items()}]):
                raise ValueError("Different projection")
            return Image(
                fingerprint([schema, keys, types, version]), rows, values, keys, types, version
            )
    except Exception:
        # Do not attach driver diagnostics, server messages or credentials to receipts.
        pass
    raise ValueError("Cannot verify the local read-only projection")


def location(root: Path) -> Path:
    return home(root) / "flow-observer"


def baseline(root: Path, cfg: Observer, image: Image) -> Row:
    return dict(
        scope=fingerprint(cfg.model_dump()),
        baseline=image.digest(),
        project=fingerprint(str(root.resolve())),
    )


def exclusive(root: Path) -> Any:
    from .local_fixture import lease

    folder = location(root)
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder or folder.is_relative_to(root):
        raise ValueError("Keep the observer outside the project")
    lock = folder / "lease.sqlite"
    if not lock.exists():
        lock.touch(exist_ok=False)
    regular(lock)
    return lease(lock)


def clear(root: Path, marker: Row, recovered: bool) -> None:
    folder = location(root)
    path = folder / "pending.json"
    if read(path) != marker:
        raise ValueError("Recovery marker changed")
    if recovered:
        dest = folder / (marker["run"] + ".json")
        if not dest.exists():
            write(dest, marker)
        if read(dest) != marker:
            raise ValueError("Mismatched recovery")
    path.unlink()


def evidence(pin: Row, run: str) -> Row:
    return dict(run=run, watch=pin["watch"], files=pin["files"], **pin["observer"])


def confirmed(root: Path, pin: Row, run: str) -> bool:
    if not re.fullmatch("[0-9a-f]{32}", run):
        return False
    folder = location(root)
    proof = folder / (run + ".json")
    return proof.exists() and read(proof) == evidence(pin, run)


def confirm_recovery(project: Path = typer.Option(Path("."), exists=True, file_okay=False)) -> None:
    """Confirm external recovery after stopping writers. Never write to a server database."""
    root = project.resolve()
    try:
        path = location(root) / "pending.json"
        regular(path)
        marker = read(path)
        cfg = configured(root)
        if not re.fullmatch("[0-9a-f]{32}", marker["run"]):
            raise ValueError("Invalid run")
        typer.echo(f"{cfg.engine} · {cfg.database} · {cfg.origin} · {marker['run']}")
        typer.confirm(
            "已停止写入并恢复隔离环境，包括观测范围以外的状态？", default=False, abort=True
        )
        with exclusive(root):
            watch = marker["watch"]
            if watch is not None and not re.fullmatch("[A-Za-z0-9_-]{1,64}", watch):
                raise ValueError("Invalid watched directory")
            files = fingerprint(snapshot(root / watch) if watch else {})
            if marker != dict(
                run=marker["run"], watch=watch, files=files, **baseline(root, cfg, capture(cfg))
            ):
                raise ValueError("Baseline differs")
            clear(root, marker, True)
        typer.echo("已核对声明范围的初始状态。复测仍需单独授权。")
    except ERRORS as exc:
        raise typer.BadParameter("请核对恢复记录、观察权限和已还原的数据。") from exc
