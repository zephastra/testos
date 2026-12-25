import json
from datetime import UTC, datetime, timedelta

import pytest
from testos_cli.file_checks import catalog
from testos_cli.main import app
from testos_contracts import ExecutionRequest
from testos_driver_sdk import DriverContext
from typer.testing import CliRunner


def inputs(root, kind, content):
    spec = dict(
        kind=kind, unique=["id"], columns={"id": "integer", "name": "string", "ok": "boolean"}
    )
    if kind == "json-records":
        spec.update(path=["records"])
    config = root / "rules.json"
    config.write_text(json.dumps(spec))
    sample = root / "data"
    sample.write_bytes(content)
    receipt = root / "report.json"
    return [str(config), str(sample), str(receipt)]


def run(args, code):
    result = CliRunner().invoke(app, ["file-check", *args])
    assert result.exit_code == code, result.output
    assert "PRIVATE" not in result.output
    return json.loads(result.stdout)


@pytest.mark.parametrize(
    ("kind", "content"),
    [
        ("csv-export", b'\xef\xbb\xbfid,name,ok\r\n1,"PRIVATE, one",true\r\n'),
        ("json-records", b'{"records":[{"id":1,"name":"PRIVATE","ok":true}]}'),
        ("json-lines", b'{"id":1,"name":"PRIVATE","ok":true}\r\n{"id":2,"name":"B","ok":false}\n'),
    ],
)
def test_receipt_pins_sample_and_rules(tmp_path, kind, content):
    args = inputs(tmp_path, kind, content)
    outcome = run(args, 0)
    assert outcome["status"] == "VERIFIED"
    receipt = tmp_path / "report.json"
    original = receipt.read_bytes()
    assert b"PRIVATE" not in original
    assert run(args, 2)["status"] == "INCONCLUSIVE"
    assert receipt.read_bytes() == original
    verify = [*args, "--verify", outcome["digest"]]
    assert run(verify, 0) == outcome
    (tmp_path / "data").write_bytes(content.replace(b"PRIVATE", b"OTHER"))
    run(verify, 2)
    (tmp_path / "data").write_bytes(content)
    receipt.write_text("{}")
    run(verify, 2)
    receipt.write_bytes(original)
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"max_rows": 3}))
    run(verify, 2)


@pytest.mark.parametrize(
    ("kind", "content"),
    [
        ("csv-export", b"id,name,ok\n1,PRIVATE,true\n01,b,false"),
        ("csv-export", b"id,name,name,ok\n1,PRIVATE,y,true"),
        ("csv-export", b"id,name,ok\n1,PRIVATE"),
        ("csv-export", b"id,name,ok\n1, ,true"),
        ("csv-export", b"id,name,ok\n"),
        ("csv-export", b"id,name,ok\n1,\xff,true"),
        ("json-records", b'{"records":[{"id":true,"name":"PRIVATE","ok":true}]}'),
        ("json-records", b'{"records":[{"id":1,"name":"PRIVATE","ok":1}]}'),
        ("json-records", b'{"records":[],"records":[]}'),
        ("json-records", b'{"records":[{"id":NaN}]}'),
        ("json-records", b'{"items":[]}'),
        ("json-records", b'{"records":[]}'),
        ("json-lines", b'{"id":1,"name":"PRIVATE","ok":true}\n\n'),
        ("json-lines", b'{"id":1,"name":"A","ok":true}\n{"id":1,"name":"B","ok":false}'),
        ("json-lines", b'{"id":1,"id":2,"name":"A","ok":true}'),
        ("json-lines", b'[]'),
    ],
)
def test_block_and_reproduce(tmp_path, kind, content):
    args = inputs(tmp_path, kind, content)
    evidence = run(args, 1)
    assert evidence["status"] == "BLOCK" and any(not c["passed"] for c in evidence["checks"])
    assert run([*args, "--verify", evidence["digest"]], 1) == evidence


def test_file_driver_registry(tmp_path):
    info = CliRunner().invoke(app, ["file-plugins"])
    assert info.exit_code == 0
    assert [p["id"] for p in json.loads(info.stdout) if p["available"]] == [
        "csv-export",
        "json-lines",
        "json-records",
    ]
    registry = catalog(b'{"items":[{"n":1.00000000000000001},{"n":1.00000000000000002}]}')
    driver = registry.create("json-records")
    req = ExecutionRequest(
        kind="json-records",
        spec=dict(kind="json-records", columns={"n": "number"}, unique=["n"], path=["items"]),
    )
    ctx = DriverContext("test", tmp_path, datetime.now(UTC) + timedelta(seconds=10))
    assert all(c.passed for c in driver.execute(ctx, req).checks)
    ctx.cancel_event.set()
    assert driver.execute(ctx, req).error
    with pytest.raises(ValueError):
        registry.create("csv-export").validate(req)
    for change in [{"unique": ["no"]}, {"url": "private"}, {"min_rows": 0}, {"path": []}]:
        with pytest.raises(ValueError):
            driver.validate(ExecutionRequest(kind=req.kind, spec=req.spec | change))


def test_oversize_file_inconclusive(tmp_path):
    args = inputs(tmp_path, "csv-export", b"x" * (1024**2 + 1))
    assert run(args, 2)["status"] == "INCONCLUSIVE"
    assert not (tmp_path / "report.json").exists()
