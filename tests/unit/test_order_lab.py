import json
import os
import shutil
from pathlib import Path

import pytest
from testos_cli import accept
from testos_cli import order_lab as lab
from testos_cli.agent_hook import digest, state_dir, write

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "erp"


def test_fixture_and_release_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name in ["erp.py", "load.js"]:
        shutil.copy(EXAMPLE / name, tmp_path)
    records = json.loads((EXAMPLE.parents[1] / "apps/web/src/app/erp-traces.json").read_text())
    assert [r["gate"] for r in records] == ["PASS", "BLOCK", "PASS"]
    assert len(records[1]["affected"]) == 9 and records[1]["difference"] == 89100
    assert all(r["load"]["failed"] == 0 and r["cleaned"] for r in records)
    monkeypatch.setattr(lab, "run_one", lambda _, stage: records[lab.STAGES.index(stage)])
    plan = accept.propose(tmp_path, lab.RULE, False)
    key = digest(plan)
    directory = state_dir(tmp_path) / "acceptance" / key
    directory.mkdir(parents=True)
    write(directory / "plan.json", json.dumps(plan))
    bad = accept.execute_plan(tmp_path, key)
    assert bad["gate"] == "BLOCK" and "ERP-017" in bad["feedback"]
    fixed = accept.execute_plan(tmp_path, key, True)
    assert fixed["gate"] == "PASS" and fixed["previous_gate"] == "BLOCK"
    assert fixed["performance_gate"] == "NOT_ASSESSED"
    assert json.loads((directory/"agent-feedback.json").read_text(encoding="utf8"))["gate"]=="BLOCK"
    records[0]["cleaned"] = False
    assert lab.run_lab(tmp_path, True)["gate"] == "INCONCLUSIVE"
    (tmp_path / "load.js").write_text("/* no requests */")
    with pytest.raises(ValueError):
        accept.execute_plan(tmp_path, key)


@pytest.mark.skipif(os.getenv("TESTOS_ERP_E2E") != "1", reason="Requires local k6 and Chromium")
def test_real_erp_flows() -> None:
    rows = [lab.run_one(EXAMPLE, stage) for stage in lab.STAGES]
    assert [r["gate"] for r in rows] == ["PASS", "BLOCK", "PASS"]
    assert [r["stock"] for r in rows] == [92, 83, 92]
    assert [r["difference"] for r in rows] == [0, 89100, 0]
    assert all(r["cleaned"] and r["load"]["requests"] == 88 for r in rows)
