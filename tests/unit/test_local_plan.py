"""Unknown repositories are inputs, never executable programs during planning."""

import json

import pytest
from testos_cli.local_plan import prepare
from testos_cli.main import app
from typer.testing import CliRunner

ORIGIN = "http://127.0.0.1:4219"


def contract():
    schema = dict(type="object", required=["number"], properties={"number": dict(type="integer")})
    op = dict(responses={"200": dict(content={"application/json": dict(schema=schema)})})
    return dict(
        openapi="3.1.0",
        servers=[dict(url="https://external.invalid")],
        paths={
            "/books": dict(get=op),
            "/new": dict(post=op),
            "/members": dict(get=dict(**op, security=[dict(auth=[])])),
        },
    )


@pytest.mark.parametrize(
    "filename,code",
    [
        ("app.py", "raise Exception('DO NOT RUN')"),
        ("index.js", "throw Error('DO NOT RUN')"),
    ],
)
def test_drafts_do_not_connect(tmp_path, filename, code, monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("No outgoing requests during preparation")

    monkeypatch.setattr("socket.socket.connect", deny)
    (tmp_path / filename).write_text(code)
    (tmp_path / "openapi.json").write_text(json.dumps(contract()))
    draft = prepare(tmp_path, ORIGIN)
    assert draft["execution"] == "NOT_RUN" and draft["inventory"]["languages"]
    assert "external.invalid" not in json.dumps(draft)
    assert "partial_api_scope" in draft["gaps"]
    assert [s["path"] for s in draft["plans"]["api"]["steps"]] == ["/books"]
    assert draft["plans"]["ui"]["discover"] and not draft["plans"]["ui"]["toggles"]
    assert "verify" not in draft["plans"]
    assert not prepare(tmp_path)["plans"]
    target = tmp_path / "destination"
    cli = CliRunner()
    args = ["plan-local", str(tmp_path), "--origin", ORIGIN, "--out", str(target)]
    assert cli.invoke(app, args).exit_code == 0
    assert json.loads((target / "api.json").read_text()) == draft["plans"]["api"]
    assert cli.invoke(app, args).exit_code == 2


def test_mixed_specs_and_unknown_origin(tmp_path):
    for name in ["openapi.json", "swagger.json"]:
        (tmp_path / name).write_text(json.dumps(contract()))
    result = prepare(tmp_path, ORIGIN)
    assert "api" not in result["plans"] and "select_one_spec" in result["gaps"]
    for origin in ["https://example.invalid", "http://127.0.0.1:9000/path", "http://127.0.0.1:22"]:
        with pytest.raises(ValueError):
            prepare(tmp_path, origin)
    with pytest.raises(ValueError):
        prepare(tmp_path, ORIGIN, tour=tmp_path)


def test_reviewed_api_without_source_or_contract(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    build = tmp_path / "dist"
    build.mkdir()
    (build / "bundle.js").write_text("throw 'not source'")
    path = tmp_path / "manual.json"
    path.write_text(
        json.dumps(dict(origin=ORIGIN, steps=[dict(path="/public", expect=dict(count=2))]))
    )
    data = prepare(tmp_path, ORIGIN, api_file=path)
    assert data["inventory"]["module_types"] == ["Node.js"]
    assert not data["inventory"]["source_detected"]
    assert data["plans"]["api"]["steps"][0]["expect"] == {"count": 2}
    assert data["execution"] == "NOT_RUN"
    for origin in ("", "http://127.0.0.1:9999"):
        with pytest.raises(ValueError):
            prepare(tmp_path, origin, api_file=path)
    with pytest.raises(ValueError):
        prepare(tmp_path, ORIGIN, api_file=path, spec=path)
