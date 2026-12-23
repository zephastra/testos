"""Discover reviewed local controls once. Compile anonymous actions without making requests."""

import json
import re
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import typer
from testos_contracts.form import FormSequence, RecordExpectations, SequenceStep
from testos_contracts.form_shape import Binding, FormShape, Move
from testos_gui.form_scan import document, inspect_form, output, unique

from .form_check import FAILURES, check, digest, exchange, image
from .form_workflow import register
from .local_fixture import WORKING, Fixture
from .local_observer import Invariant
from .local_retest import read, write
from .local_verification import browser_pin
from .project_history import home
from .project_scan import fingerprint

Row = dict[str, Any]
FILE = r"[A-Za-z0-9_-]{1,100}\.py"


def next_key(fixture: Fixture, rule: Binding) -> int:
    probe = Invariant(file=WORKING, table=rule.table, column=rule.column, rows=0, total=0)
    pairs: list[tuple[int, int]] = []
    probe.observe(
        fixture.folder, probe.identity(fixture.folder), key=rule.key, collect_pairs=pairs.extend
    )
    candidate = max((key for key, _ in pairs), default=0) + 1
    if not 1 <= candidate <= 999999995:
        raise ValueError("No safe key range")
    return candidate


def observe(root: Path, adapter: str, key: str, rule: Binding, approved: str = "") -> Row:
    if not re.fullmatch(FILE, adapter):
        raise ValueError("Choose a trusted project-root adapter")
    path = root / adapter
    fixture = Fixture(root, key)
    engine, exe = browser_pin()
    scope: Row = dict(
        format="form-source/1",
        project=fingerprint(str(root)),
        adapter=adapter,
        revision=digest(path),
        fixture=fixture.binding,
        browser=engine,
        rule=rule.model_dump(),
    )
    stamp = fingerprint(scope)
    if not approved:
        return dict(
            status="PREVIEW",
            scope=scope,
            digest=stamp,
            reads=[rule.entry, rule.result, *rule.pages.values()],
            effect="Run trusted Python with your OS privileges on a disposable SQLite "
            "copy. GET only. No external effects allowed.",
        )
    if approved != stamp:
        raise ValueError("Review source first")
    from playwright.sync_api import sync_playwright

    with fixture.exclusive():
        if fixture.pending.exists() or not fixture.matches():
            raise ValueError("Recover the fixture")
        before = image(fixture)

        def get(route: str) -> str:
            response = exchange(path, scope["revision"], fixture.work, rule.role, route)
            html = response.get("body")
            if (
                response["status"] != 200
                or response["media"] != "text/html"
                or not isinstance(html, str)
                or image(fixture) != before
            ):
                raise ValueError("GET changed data or did not return HTML")
            return html

        rid = uuid4().hex
        attempt = home(root) / "form-scans" / rid
        attempt.mkdir(parents=True, exist_ok=False)
        if attempt.resolve() != attempt:
            raise ValueError("Unsafe scan folder")
        write(attempt / "approved.json", scope)
        receipt = dict(status="INCOMPLETE", recovery="NOT_RUN")
        fixture.begin(rid)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=exe, timeout=15000)
                try:
                    links = {}
                    with document(browser, get(rule.entry)) as page:
                        routes: dict[str, str] = {str(k): v for k, v in rule.pages.items()}
                        routes["result"] = rule.result
                        for name, route in routes.items():
                            link = unique(page.locator(f'a[href="{route}"][data-testid]'))
                            links[name] = link.get_attribute("data-testid")
                    with document(browser, get(rule.result)) as page:
                        result = output(page)
                    forms = {}
                    for name, route in rule.pages.items():
                        with document(browser, get(route)) as page:
                            forms[name] = inspect_form(page).model_dump()
                finally:
                    browser.close()
            if len(set(v["submit"] for v in forms.values())) != len(forms):
                raise ValueError("Ambiguous submission targets")
            record = dict(
                scope=scope, links=links, output=result, forms=forms, first=next_key(fixture, rule)
            )
            receipt["status"] = "OBSERVED"
        finally:
            receipt["recovery"] = "FAILED"
            try:
                receipt["recovery"] = fixture.restore()
            finally:
                write(attempt / "receipt.json", receipt)
    if receipt["recovery"] != "UNCHANGED":
        raise ValueError("Observation changed data")
    code = fingerprint(record)
    info = describe(code, record)
    directory = home(root) / "form-sources"
    directory.mkdir(exist_ok=True)
    if directory.resolve() != directory:
        raise ValueError("Invalid profile directory")
    target = directory / (code + ".json")
    try:
        write(target, record)
    except FileExistsError:
        if read(target) != record:
            raise ValueError("Mismatched profile") from None
    return dict(**info, recovery=receipt["recovery"], execution="NOT_RUN", scan=rid)


def opened(root: Path, code: str) -> Row:
    if not re.fullmatch("[a-f0-9]{64}", code):
        raise ValueError("Invalid form source")
    path = home(root) / "form-sources" / (code + ".json")
    if path.resolve() != path:
        raise ValueError("Unexpected profile path")
    item = read(path)
    scope = item["scope"]
    if (
        fingerprint(item) != code
        or scope["format"] != "form-source/1"
        or scope["project"] != fingerprint(str(root))
        or not re.fullmatch(FILE, scope["adapter"])
        or digest(root / scope["adapter"]) != scope["revision"]
        or Fixture(root, scope["fixture"]["id"]).binding != scope["fixture"]
    ):
        raise ValueError("Source changed")
    return item


def describe(code: str, item: Row) -> Row:
    rule = Binding.model_validate(item["scope"]["rule"])
    bounds = {}
    for name, data in item["forms"].items():
        fields = FormShape.model_validate(data).fields
        if rule.key not in fields or fields[rule.key].kind != "number":
            raise ValueError("Missing numeric key")
        if name != "delete":
            field = fields.get(rule.column)
            if not field or field.kind not in ("number", "select") or not field.boundaries():
                raise ValueError("Expected a bounded integer or public numeric options")
            bounds[name] = dict(samples=field.boundaries(), **field.model_dump())
    return dict(
        profile=code,
        source=rule.source,
        role=rule.role,
        metric=rule.metric,
        bounds=bounds,
        operations=list(rule.pages),
        first=item["first"],
    )


def catalog(root: Path) -> Row:
    folder = home(root) / "form-sources"
    profiles = []
    stale = 0
    if folder.resolve() == folder:
        for path in sorted(folder.glob("*.json"))[:64]:
            try:
                profiles.append(describe(path.stem, opened(root, path.stem)))
            except FAILURES:
                stale += 1
    return dict(profiles=profiles, stale=stale)


def compile_steps(
    item: Row, actions: list[Move], expectations: RecordExpectations | None = None
) -> FormSequence:
    rule = Binding.model_validate(item["scope"]["rule"])
    steps = []
    controls = []
    state: dict[int, int | None] = {}
    if not 1 <= len(actions) <= 6:
        raise ValueError("Review one to six actions")
    if expectations and len(actions) != len(expectations.steps):
        raise ValueError("Expected a rule for each action")
    for i, move in enumerate(actions):
        change = expectations.steps[i] if expectations else None
        name = move.operation
        if name not in rule.pages:
            raise ValueError("No observed control for this action")
        shape = FormShape.model_validate(item["forms"][name])
        if name == "create" and move.slot != len(state) + 1:
            raise ValueError("Assign slots in order")
        record = item["first"] + move.slot - 1
        if change and (name, move.slot, move.value) != (
            change.operation,
            change.slot,
            change.input,
        ):
            raise ValueError("Action differs from expected input")
        after = change.expected if change else move.value
        if (name == "delete") != (after is None):
            raise ValueError("A value is required except when deleting")
        fields: Row = {rule.key: record}
        lengths = {}
        if name != "delete":
            fields[rule.column] = move.value
        for key, field in shape.fields.items():
            if key in fields:
                continue
            if field.kind not in ("text", "email"):
                raise ValueError("Unmapped field")
            lengths[key] = field.sample_length()
            fields[key] = "case-email" if field.kind == "email" else "case-text"
        if fields.keys() != shape.fields.keys():
            raise ValueError("Missing input")
        step = SequenceStep.model_validate(
            dict(
                **rule.model_dump(exclude={"pages", "result", "entry"}),
                page=rule.pages[name],
                form_id=shape.form_id,
                submit=shape.submit,
                output_id=shape.output_id,
                fields=fields,
                lengths=lengths or None,
                operation=name,
                record=record,
                before=state.get(move.slot),
                after=after,
                expected_status=change.status if change else 200,
                journey=dict(
                    entry=rule.entry,
                    result=rule.result,
                    output_id=item["output"],
                    form_link=item["links"][name],
                    result_link=item["links"]["result"],
                    sample="s" + fingerprint(actions_data(actions))[:16],
                ),
            )
        )
        values = step.synthetic()
        for k, v in shape.fields.items():
            if not v.accepts(fields[k] if type(fields[k]) is int else values[k]):
                raise ValueError("Sample outside observed bounds")
        controls.append(fingerprint(shape.model_dump()))
        steps.append(step)
        state[move.slot] = after
    return FormSequence(
        version=4 if expectations else 3, steps=steps, controls=controls, expectations=expectations
    )


def actions_data(actions: list[Move]) -> list[Row]:
    return [m.model_dump() for m in actions]


def prepare(
    root: Path,
    code: str,
    actions: list[Move],
    *,
    bind: bool = False,
    expectations: RecordExpectations | None = None,
) -> Row:
    item = opened(root, code)
    plan = compile_steps(item, actions, expectations)
    source = item["scope"]
    preview = check(
        root,
        plan,
        root / source["adapter"],
        source["fixture"]["id"],
        "",
        expected_revision=source["revision"],
        expected_fixture=source["fixture"],
    )
    result: Row = dict(
        status="DRAFT",
        execution="NOT_RUN",
        release="UNDECIDED",
        source=code,
        projected=[
            {k: s["after"][k] for k in ("rows", "total")} for s in preview["scope"]["steps"]
        ],
    )
    if expectations:
        result["expectations"] = expectations.model_dump()
        result["rule_sha"] = fingerprint(expectations.model_dump())
    if bind:
        result["workflow"] = register(root, preview)
    return result


def form_discover(
    adapter: Annotated[str, typer.Argument(help="Trusted project-root Python filename")],
    fixture: str = typer.Option(...),
    source: str = typer.Option(...),
    role: str = typer.Option(...),
    entry: str = typer.Option(...),
    result: str = typer.Option(...),
    readback: str = typer.Option(...),
    api_field: str = typer.Option(...),
    metric: str = typer.Option(...),
    table: str = typer.Option(...),
    key: str = typer.Option(...),
    column: str = typer.Option(...),
    create_page: str = typer.Option(...),
    update_page: str = "",
    delete_page: str = "",
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = "",
) -> None:
    """Preview or inspect public HTML in a disposable adapter. No submissions."""
    pages = dict(create=create_page, update=update_page, delete=delete_page)
    try:
        rule = Binding.model_validate(
            dict(
                source=source,
                role=role,
                entry=entry,
                result=result,
                readback=readback,
                api_field=api_field.split("."),
                metric=metric,
                table=table,
                key=key,
                column=column,
                pages={k: v for k, v in pages.items() if v},
            )
        )
        data = observe(project.resolve(), adapter, fixture, rule, approve)
    except Exception:
        raise typer.BadParameter(
            "Check trusted adapter, approved GETs, public native fields and recovery status"
        ) from None
    typer.echo(json.dumps(data, indent=2))


def generate_plan(
    root: Path,
    profile: str,
    generate: str,
    records: int,
    updates: int,
    expected: str,
    page_rows: str,
    api_rows: str,
    rule_revision: int,
) -> tuple[Row, list[Move], RecordExpectations | None]:
    """One draft and registration path for both the CLI and local workflow editor."""
    from .form_generate import review, samples

    if type(rule_revision) is not int or not 1 <= rule_revision <= 1_000_000_000:
        raise ValueError("Invalid rule revision")
    for arg in (expected, page_rows, api_rows):
        if not isinstance(arg, str) or len(arg) > 512:
            raise ValueError("Expected a bounded mapping")
    item = opened(root, profile)
    moves = samples(item, generate, records, updates=updates)
    proposal, rule = review(item, moves, expected, page_rows, api_rows, rule_revision)
    if rule is None:
        compile_steps(item, moves)
        return dict(proposal, profile=profile), moves, None
    data = prepare(root, profile, moves, bind=True, expectations=rule)
    return data, moves, rule


def form_plan(
    profile: str = "",
    step: list[str] = typer.Option([]),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    export: Path | None = None,
    expectations: Path | None = None,
    review_template: Annotated[
        Path | None,
        typer.Option(help="Write an incomplete local expectations JSON with --generate."),
    ] = None,
    generate: Annotated[
        str, typer.Option(help="Last action to draft: create, update or delete.")
    ] = "",
    records: Annotated[int, typer.Option(min=1, max=2)] = 1,
    updates: Annotated[int, typer.Option(min=1, max=4, help="Updates per new record.")] = 1,
    expected: Annotated[str, typer.Option(help="Explicit same or ordered stored integers.")] = "",
    page_rows: Annotated[
        str, typer.Option(help="Complete HTML table as id:keyIndex:valueIndex.")
    ] = "",
    api_rows: Annotated[str, typer.Option(help="Complete JSON list as path:key:value.")] = "",
    rule_revision: Annotated[int, typer.Option(min=1, max=1_000_000_000)] = 1,
) -> None:
    """Draft actions via --generate, --step or reviewed --expectations. No submission."""
    root = project.resolve()
    try:
        if review_template and (
            not generate
            or expected
            or page_rows
            or api_rows
            or export
            or review_template.suffix.lower() != ".json"
        ):
            raise typer.BadParameter(
                "Use --review-template only with --generate and a new JSON file"
            )
        if generate and (expectations or step):
            raise typer.BadParameter("Choose generation or explicit steps and rules")
        if not generate and (
            expected or api_rows or page_rows or records != 1 or updates != 1 or rule_revision != 1
        ):
            raise typer.BadParameter("Specify --generate create, update or delete first")
        if not generate and not profile and not step and not export and not expectations:
            typer.echo(json.dumps(catalog(root), indent=2))
            return
        moves = []
        for part in step:
            op, slot, *raw = part.split(":")
            if len(raw) > 1:
                raise ValueError("Extra fields")
            moves.append(
                Move.model_validate(
                    dict(operation=op, slot=int(slot), value=int(raw[0]) if raw else None)
                )
            )
        rule = RecordExpectations.model_validate(read(expectations)) if expectations else None
        if generate:
            data, moves, rule = generate_plan(
                root,
                profile,
                generate,
                records,
                updates,
                expected,
                page_rows,
                api_rows,
                rule_revision,
            )
            if rule is None:
                if review_template:
                    from .form_generate import expectation_template

                    sheet = expectation_template(opened(root, profile), moves, rule_revision)
                    with review_template.open("x", encoding="utf8") as stream:
                        json.dump(sheet, stream, indent=2, ensure_ascii=False, allow_nan=False)
                        stream.write("\n")
                    data["review_template"] = "INCOMPLETE"
                typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
                return
        else:
            if rule and not moves:
                moves = [
                    Move(operation=x.operation, slot=x.slot, value=x.input) for x in rule.steps
                ]
            data = prepare(root, profile, moves, bind=True, expectations=rule)
        if export:
            if export.suffix.lower() != ".json":
                raise ValueError("Choose a new JSON file")
            write(export, compile_steps(opened(root, profile), moves, rule).model_dump())
        typer.echo(json.dumps(data, indent=2))
    except FAILURES:
        raise typer.BadParameter(
            "Check profile, operation, readback mappings, expected values, bounds and export path"
        ) from None
