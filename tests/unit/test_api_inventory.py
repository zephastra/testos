from pathlib import Path

import pytest
from testos_cli.api_inventory import routes
from testos_cli.project_checks import prepare, run
from testos_cli.project_scan import fingerprint, scan


def test_read_only_sources(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / ".store"))
    source = tmp_path / "main.py"
    source.write_text("""from fastapi import FastAPI, APIRouter as Router
import never_import_this_fixture
app=FastAPI()
router=Router()
@app.get("/orders/{id}")
async def read(): pass
@router.post(path="/token")
def post(): pass
@router.delete(f"/{private}")
def remove(): pass
@other.get("/unknown")
def other(): pass
""")
    (tmp_path / "test_main.http").write_text("GET http://127.0.0.1/never-read")
    http = []
    files = {}
    row = scan(tmp_path, inventory=files, http=http)
    assert http == [dict(file="test_main.http")]
    assert list(files) == ["main.py"] and not row["tests"]
    assert scan(tmp_path)["snapshot"] == row["snapshot"]
    inv = routes(files)
    assert inv["total"] == 3 and inv["fastapi"]
    assert [r["path"] for r in inv["routes"]] == ["/orders/{id}", None, None]
    req = dict(snapshot=row["snapshot"], method="analysis")
    plan, files = prepare(tmp_path, req)
    assert run(tmp_path, plan, files, fingerprint(plan))["gate"] == "CHECKED"
    source.write_text("def broken(items=[]): pass")
    with pytest.raises(ValueError):
        prepare(tmp_path, req)
    new, files = prepare(tmp_path, dict(req, snapshot=scan(tmp_path)["snapshot"]))
    assert run(tmp_path, new, files, fingerprint(new))["gate"] == "INCONCLUSIVE"
    assert new["analysis"]["count"] == 1
