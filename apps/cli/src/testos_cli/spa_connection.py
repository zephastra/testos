"""An operator owns the running local service, credentials and reset process."""

import json
import os
import re
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import unquote, urlsplit

from pydantic import Field, model_validator
from testos_contracts.form import Name
from testos_contracts.form_shape import PublicSpec
from testos_contracts.spa import Digest, SpaEdit, SpaIntake, SpaSetup, Text

from .local_api import decode
from .local_retest import read
from .project_scan import fingerprint as sha
from .spa_journal import Stream
from .spa_setup import LearnedSite
from .spa_storage import Row, valid

Reference = Annotated[str, Field(pattern=r"^env:TESTOS_[A-Z0-9_]{1,48}$")]


class Connection(PublicSpec):
    target: str = Field(pattern=r"^http://127\.0\.0\.1:[0-9]{4,5}$")
    policy: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}\.json$")
    session: Reference
    database: Reference | None = None
    recovery: Literal["external"] | None = None

    @model_validator(mode="after")
    def check_target(self) -> Self:
        if not urlsplit(self.target).port or self.recovery and not self.database:
            raise ValueError("Check local target and recovery")
        return self


class Policy(PublicSpec):
    scope: SpaIntake
    action: Text
    auth: Literal["basic", "bearer"]
    revision: Digest
    columns: dict[Name, list[Name]]
    preserved: Digest | None = None
    streams: dict[Name, Stream] = Field(default_factory=dict)
    expected: dict[Name, list[Any]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_policy(self) -> Self:
        if (
            self.action not in self.scope.labels
            or set(self.columns) != set(self.scope.tables)
            or any(
                not cols or len(set(cols)) != len(cols) or not all(map(valid, cols))
                for cols in self.columns.values()
            )
            or set(self.streams) != set(self.expected)
            or "preserved" in self.streams
        ):
            raise ValueError("Incomplete scope or independent checks")
        return self


def load_connection(path: Path) -> tuple[Connection, Policy]:
    config = Connection.model_validate_json(json.dumps(read(path)))
    return config, Policy.model_validate_json(json.dumps(read(path.with_name(config.policy))))


def database_options(raw: str) -> Row:
    # Never pass user-supplied options, service names, file references or multiple hosts.
    url = urlsplit(raw)
    if (
        url.scheme not in ("postgresql", "postgres")
        or url.hostname != "127.0.0.1"
        or not url.port
        or url.query
        or url.fragment
        or not re.fullmatch(r"/[A-Za-z][A-Za-z0-9_]{0,62}", url.path)
        or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,62}", url.username or "")
        or not url.password
    ):
        raise ValueError("Use a local read-only database reference")
    return dict(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=url.port,
        user=url.username,
        password=unquote(url.password),
        dbname=url.path[1:],
    )


class Reader:
    """Session and read-only database access, with no execution plan."""

    def __init__(self, config: Connection, auth: str):
        self.config, self.origin = config, config.target
        credentials = decode(os.environ[config.session[4:]].encode())
        self.identity, self.password = credentials["identity"], credentials["password"]
        self.token = credentials.get("bearer", "")
        if not all(
            type(s) is str and 0 < len(s) <= 4096
            for s in (
                self.identity,
                self.password,
                self.token if config.database and auth == "bearer" else self.identity,
            )
        ):
            raise ValueError("Missing test session")
        self._db = database_options(os.environ[config.database[4:]]) if config.database else {}
        self.descriptor = {k: v for k, v in self._db.items() if k != "password"}

    def sql(self, statement: str) -> str:
        """Only accepts fixed internal read templates. The caller cannot supply SQL."""
        import psycopg
        from psycopg.types.json import set_json_loads

        if not self._db or not statement.startswith(
            "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; "
        ):
            raise ValueError("A reviewed PostgreSQL read is required")
        with psycopg.connect(
            **self._db,
            connect_timeout=5,
            autocommit=True,
            options="-c default_transaction_read_only=on -c statement_timeout=4000",
        ) as db:
            with db.cursor() as cur:
                cur.execute("""SELECT NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)
                    AND current_setting('transaction_read_only')='on'
                    AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_class c
                      JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid
                      WHERE n.nspname='public' AND c.relkind IN ('r','p','v','f')
                      AND (has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')
                      OR has_any_column_privilege(c.oid,'INSERT,UPDATE')))
                    FROM pg_catalog.pg_roles WHERE rolname=current_user""")
                if cur.fetchone() != (True,):
                    raise ValueError("A dedicated read-only role is required")
                set_json_loads(
                    lambda raw: raw if isinstance(raw, str) else bytes(raw).decode(), cur
                )
                cur.execute(statement, prepare=False)
                outputs = []
                while True:
                    if cur.description:
                        outputs.extend(cur.fetchmany(2))
                    if not cur.nextset():
                        break
                if len(outputs) != 1 or len(outputs[0]) != 1 or not isinstance(outputs[0][0], str):
                    raise ValueError("Incomplete snapshot")
                return outputs[0][0]


class Running(Reader):
    """No deployment or reset methods. Source revision is an operator-supplied assertion."""

    def __init__(self, config: Connection, policy: Policy):
        super().__init__(config, policy.auth)
        self.policy = policy
        self.binding = sha(
            [
                config.model_dump(mode="json"),
                policy.model_dump(mode="json"),
                self.descriptor,
                self.identity,
            ]
        )
        self.seed = sha(
            [policy.scope.before, policy.preserved, {k: sha([]) for k in policy.streams}]
        )

    def revision(self) -> str:
        return self.policy.revision

    def site(self, profile: SpaSetup) -> LearnedSite:
        if not self.policy.preserved or not self.config.database:
            raise ValueError("Approve the independent baseline first")
        return LearnedSite(
            self,
            profile,
            self.identity,
            self.password,
            self.token,
            projection=self.policy.columns,
            streams=self.policy.streams,
            basic=self.policy.auth == "basic",
        )

    def learn(self, profile: SpaSetup) -> tuple[LearnedSite, SpaEdit]:
        site = self.site(profile)
        pins = {name: (sha([]), sha(rows)) for name, rows in self.policy.expected.items()}
        plan = site.learn(pins)
        if (
            plan.before != self.policy.scope.before
            or plan.projections["preserved"] != (self.policy.preserved,) * 2
        ):
            raise ValueError("Independent baseline mismatch")
        return site, plan
