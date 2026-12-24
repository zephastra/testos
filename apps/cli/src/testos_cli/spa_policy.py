"""Draft one local SPA policy offline from a browser trace and optional column grants."""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import typer
from pydantic import TypeAdapter, ValidationError
from testos_contracts.form import Route
from testos_contracts.spa import SpaIntake

from .local_api import decode
from .local_fixture import regular
from .local_retest import read, write
from .project_scan import fingerprint as sha
from .spa_connection import Connection, Policy, database_options
from .spa_flow import leaves
from .spa_storage import Row, valid

FORMAT = "spa-policy-review/1"
ROUTE = TypeAdapter(Route)
READ = re.compile(r"/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9]+)?")
PRIVATE = re.compile(
    r"password|secret|credential|cookie|token|api[_-]?key|session|csrf|otp|[a-z0-9_-]{28}", re.I
)


def observe(har: Path, origin: str, page: str, assets: str) -> tuple[Row, Row]:
    """Only inspect local request metadata. Do not persist any raw trace or response."""
    regular(har)
    trace = decode(har.read_bytes())
    entries = trace["log"]["entries"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 2000:
        raise ValueError("Need a bounded recording")
    reads: set[str] = set()
    queries: set[str] = set()
    edits = 0
    mutation: tuple[str, str] | None = None
    posts: set[str] = set()
    skipped = 0
    seen = False
    for entry in entries:
        req = entry["request"]
        method, url = req["method"], req["url"]
        if seen and entry.get("_resourceType") == "document":
            break
        if not url.startswith(origin + "/") or any(ord(c) < 32 for c in url):
            skipped += 1
            continue
        parsed = urlsplit(url)
        path = parsed.path
        if method == "GET" and path == page and not parsed.query and not parsed.fragment:
            seen = True
            continue
        if not seen:
            skipped += 1
            continue
        if method in ("PUT", "PATCH", "DELETE"):
            edits += 1
        if method == "GET" and path.startswith(assets + "/"):
            continue
        if (
            not READ.fullmatch(path)
            or PRIVATE.search(path)
            or len(path) > 128
            or parsed.fragment
            or (method != "GET" and (parsed.query or "." in path))
        ):
            skipped += 1
            continue
        if method == "GET":
            reads.add(path)
            if parsed.query:
                queries.add(path)
        elif method in ("PUT", "PATCH"):
            mutation = method, path
        elif method == "POST":
            posts.add(path)
        else:
            skipped += 1
    if not seen or len(reads) > 64 or len(posts) > 16:
        raise ValueError("Use one recorded page")
    observed: Row = dict(reads=sorted(reads))
    if edits == 1 and mutation and mutation[1] in reads:
        observed["method"], observed["endpoint"] = mutation
    return observed, dict(
        skipped=skipped, query_paths=sorted(queries), post_hints=sorted(posts), edits=edits
    )


def granted_columns(database: str, tables: list[str]) -> dict[str, list[str]]:
    """Read only explicitly granted metadata. Whole-table grants need a manual projection."""
    import psycopg

    opts = database_options(os.environ[database[4:]])
    with psycopg.connect(
        **opts,
        connect_timeout=5,
        autocommit=True,
        options="-c default_transaction_read_only=on -c statement_timeout=4000",
    ) as db:
        rows = db.execute(
            """
            SELECT c.relname,a.attname
              FROM pg_catalog.pg_class c
              JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid
              JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
              JOIN pg_catalog.pg_roles r ON r.rolname=current_user
             WHERE n.nspname='public' AND c.relkind='r' AND NOT c.relrowsecurity
               AND c.relname::text=ANY(%s::text[]) AND a.attnum>0 AND NOT a.attisdropped
               AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls)
               AND NOT pg_catalog.has_table_privilege(c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
               AND NOT pg_catalog.has_any_column_privilege(c.oid,'INSERT,UPDATE')
               AND pg_catalog.has_column_privilege(c.oid,a.attnum,'SELECT')
             ORDER BY c.relname, a.attnum LIMIT 81
        """,
            (tables,),
        ).fetchall()
    cols: dict[str, list[str]] = {name: [] for name in tables}
    for table, col in rows:
        if not valid(col):
            raise ValueError("Review column grants")
        cols[table].append(col)
    if any(not 1 <= len(group) <= 16 for group in cols.values()):
        raise ValueError("Missing or broad grants")
    return cols


def load_settings(path: Path) -> Connection:
    return Connection.model_validate_json(json.dumps(read(path)))


def generate(
    config: Connection,
    har: Path,
    page: str,
    assets: str,
    tables: list[str],
    grants: bool,
    checks: Path | None,
) -> Row:
    if (
        not 1 <= len(tables) <= 5
        or len(set(tables)) != len(tables)
        or not all(map(valid, tables))
        or assets.endswith("/")
        or page.startswith(assets + "/")
    ):
        raise ValueError("Review scope")
    observed, notes = observe(
        har, config.target, ROUTE.validate_python(page), ROUTE.validate_python(assets)
    )
    columns: Row = {}
    if grants:
        if not config.database:
            raise ValueError("Missing read-only database")
        columns = granted_columns(config.database, tables)
    journal = read(checks) if checks else dict(streams=None, expected=None)
    if set(journal) != {"streams", "expected"} or (
        checks and not all(isinstance(v, dict) for v in journal.values())
    ):
        raise ValueError("Review journal")
    supplied = dict(scope=dict(page=page, assets=assets, tables=tables))
    fields = dict(
        role=None,
        sign_in=None,
        login_path=None,
        labels=None,
        status=None,
        before=None,
        changes=None,
        method=None,
        endpoint=None,
    )
    scope = {**fields, **supplied["scope"], **observed}
    candidate = dict(
        scope=scope,
        columns=columns or {t: None for t in tables},
        action=None,
        auth=None,
        revision=None,
        **journal,
    )
    return dict(
        format=FORMAT,
        binding=sha(config.model_dump(mode="json")),
        notes=notes,
        supplied=supplied,
        checks=journal if checks else {},
        candidate=candidate,
    )


def entries(obj: Row) -> Row:
    """Count literal values, treating permission sets as unordered."""
    data = json.loads(json.dumps(obj))
    groups: Row = {}
    scope = data.get("scope", {})
    for key in ("tables", "reads", "labels", "suppress"):
        if isinstance(scope.get(key), list):
            groups["/scope/" + key] = scope.pop(key)
    for table, cols in data.pop("columns", {}).items():
        if cols is not None:
            groups["/columns/" + table] = cols
    values = leaves(data)
    for path, group in groups.items():
        for entry in group:
            identifier = path + "/" + sha(entry)
            if identifier in values:
                raise ValueError("Duplicate scope item")
            values[identifier] = entry
    return values


def compare(initial: Row, reviewed: Row) -> Row:
    final = entries(reviewed)
    original = entries(initial["candidate"])
    supplied = entries(initial["supplied"])
    checks = entries(initial["checks"])
    same = {k for k, v in original.items() if k in final and final[k] == v}
    generated = same - supplied.keys() - checks.keys()
    if len(final) != len(leaves(reviewed)):
        raise ValueError("Unaccounted policy values")
    return dict(
        total=len(final),
        observed=len(generated),
        declared=len(same & supplied.keys()),
        checks_reused=len(same & checks.keys()),
        added=len(final.keys() - original.keys()),
        corrected=len((original.keys() & final.keys()) - same),
        removed=len(original.keys() - final.keys()),
    )


def reviewed(folder: Path, config: Connection) -> tuple[Row, Row]:
    initial = read(folder / "source.json")
    sheet = read(folder / "review.json")
    if (
        initial["format"] != FORMAT
        or initial["binding"] != sha(config.model_dump(mode="json"))
        or set(sheet) != {"source", "policy"}
        or sheet["source"] != sha(initial)
    ):
        raise ValueError("Review source")
    raw = sheet["policy"]
    if not {"streams", "expected"} <= raw.keys():
        raise ValueError("Explicitly declare journal coverage")
    policy = Policy.model_validate_json(json.dumps(raw))
    proposed_columns = initial["candidate"]["columns"]
    if (
        policy.scope.page != initial["supplied"]["scope"]["page"]
        or policy.scope.assets != initial["supplied"]["scope"]["assets"]
        or set(policy.scope.tables) != set(initial["supplied"]["scope"]["tables"])
        or any(sha(raw[k]) != sha(v) for k, v in initial["checks"].items())
        or any(
            cols is not None and not set(policy.columns[t]) <= set(cols)
            for t, cols in proposed_columns.items()
        )
    ):
        raise ValueError("Review a new scope separately")
    data = policy.model_dump(mode="json")
    digest = sha([sheet["source"], data])
    return data, dict(
        digest=digest,
        counts=compare(initial, data),
        writes=0,
        business="NOT_RUN",
        method=policy.scope.method,
        read_paths=len(policy.scope.reads),
        protected_tables=len(policy.columns),
        journal_checks=len(policy.streams),
        baseline="SUPPLIED" if policy.preserved else "NEEDS_REVIEW",
        query_paths=initial["notes"]["query_paths"],
    )


def spa_policy(
    settings: Path,
    folder: Path,
    har: Path | None = None,
    page: str | None = None,
    assets: str | None = None,
    table: list[str] | None = None,
    grants: bool = False,
    checks: Path | None = None,
    review: bool = False,
    accept: str | None = None,
) -> None:
    """Prepare, review and export one local policy. Never replay the HAR or approve a run.

    Start with --har FILE --page PATH --assets DIR and one --table NAME per table.
    Optionally inspect column grants with --grants or reuse independent --checks FILE.
    Complete FOLDER/review.json, inspect with --review, then --accept DIGEST.
    """
    hint = "Check the local settings, trace, selected page, tables and optional grants"
    try:
        settings, folder = settings.absolute(), folder.absolute()
        config = load_settings(settings)
        if review or accept is not None:
            hint = "Review the source, policy fields, journal checks and digest"
            if (
                any(arg is not None for arg in (har, page, assets, table, checks))
                or grants
                or (review and accept is not None)
            ):
                raise ValueError("Choose one stage")
            data, summary = reviewed(folder, config)
            if accept is None:
                result = dict(status="REVIEW", **summary)
            else:
                if accept != summary["digest"]:
                    raise ValueError("Changed review")
                output = settings.with_name(config.policy)
                receipt = folder / "receipt.json"
                if (
                    output.exists()
                    or output.is_symlink()
                    or receipt.exists()
                    or receipt.is_symlink()
                ):
                    raise FileExistsError()
                result = dict(status="EXPORTED", **summary)
                with output.open("x", encoding="utf8") as file:
                    json.dump(data, file, ensure_ascii=False, indent=2)
                write(receipt, dict(**result, policy_digest=sha(data)))
        else:
            if not har or not page or not assets or not table:
                raise ValueError("Need a trace and scope")
            initial = generate(
                config,
                har.absolute(),
                page,
                assets,
                table,
                grants,
                checks.absolute() if checks else None,
            )
            folder.mkdir(parents=True)
            write(folder / "source.json", initial)
            sheet = dict(source=sha(initial), policy=initial["candidate"])
            with (folder / "review.json").open("x", encoding="utf8") as file:
                json.dump(sheet, file, ensure_ascii=False, indent=2)
            result = dict(
                status="DRAFT", file="review.json", business="NOT_RUN", writes=0, **initial["notes"]
            )
    except ValidationError as err:
        # Never print a value or a user-supplied key.
        missing = set()
        for issue in err.errors(include_input=False):
            loc = issue["loc"]
            if len(loc) > 1 and loc[0] == "scope" and loc[1] in SpaIntake.model_fields:
                missing.add("scope." + str(loc[1]))
            elif loc and loc[0] in Policy.model_fields:
                missing.add(str(loc[0]))
        raise typer.BadParameter(hint + " " + ", ".join(sorted(missing))) from None
    except FileExistsError:
        raise typer.BadParameter("Use a fresh directory and a new policy filename") from None
    except Exception as err:
        raise typer.BadParameter(f"{hint} ({type(err).__name__})") from None
    typer.echo(json.dumps(result))
