import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from testos_api import independent as review
from testos_cli import accept
from testos_cli.agent_hook import state_dir
from testos_cli.main import app
from testos_cli.payment import DRIVER, RULE, replay
from testos_contracts import AccessContext, PrincipalKind
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples/payment"


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copy(EXAMPLE / "payment.py", tmp_path)
    return tmp_path


def test_payment_review_and_repair(shop: Path) -> None:
    published = json.loads((ROOT / "apps/web/src/app/payment-traces.json").read_text())
    runner = CliRunner()
    request = ["accept", str(shop), "--requirement", RULE]
    declined = runner.invoke(app, request, input="n\n")
    assert declined.exit_code != 0 and not (state_dir(shop) / "acceptance").exists()
    bad = runner.invoke(app, request, input="y\n")
    assert bad.exit_code == 1 and "evt-2" in bad.output, bad.output
    key = re.findall(r"--run ([0-9a-f]{64})", bad.output)[0]
    folder = state_dir(shop) / "acceptance" / key
    first = json.loads(next(folder.glob("run-*.json")).read_text(encoding="utf8"))
    assert first["cases"] == published["original"]["cases"]
    assert [row["gate"] for row in first["cases"]] == ["PASS", "PASS", "BLOCK", "BLOCK"]
    shutil.copy(EXAMPLE / "fixed.py", shop / "payment.py")
    cmd = ["accept", str(shop), "--run", key]
    fixed = runner.invoke(app, cmd)
    assert fixed.exit_code == 0 and "BLOCK → PASS" in fixed.output, fixed.output
    assert len(list(folder.glob("run-*.json"))) == 2
    latest = json.loads(sorted(folder.glob("run-*.json"))[-1].read_text(encoding="utf8"))
    assert latest["cases"] == published["fixed"]["cases"]
    assert latest["plan"] == first["plan"]
    assert first["source_sha256"] != latest["source_sha256"]
    assert not list(shop.glob("*.db"))
    (folder / "plan.json").write_text("{}")
    assert runner.invoke(app, cmd).exit_code == 2
    assert len(list(folder.glob("run-*.json"))) == 2


def test_unsupported_and_missing_evidence(shop: Path) -> None:
    resp = CliRunner().invoke(app, ["accept", str(shop), "--requirement", "anything else"])
    assert resp.exit_code == 2 and "INCONCLUSIVE" in resp.output
    source = shop / "payment.py"
    source.write_text("raise RuntimeError()")
    assert replay(source)["gate"] == "INCONCLUSIVE"


def test_ai_intent_review(shop: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("testos_api.routes._record_audit", lambda *args: None)
    calls = []
    ctx = AccessContext(
        tenant_id="t", principal_id="owner", principal_kind=PrincipalKind.HUMAN, roles={"owner"}
    )
    text = "同一订单支付成功重复投递不同事件，只扣一件库存，只发一次货。"
    cfg = {"base_url": "https://model.invalid", "model": "unit"}
    monkeypatch.setattr(review, "provider_credentials", lambda _: (cfg, None))
    monkeypatch.setattr(review, "reserve_diagnosis", lambda *args: calls.append("reserve"))
    data = {
        "driver": DRIVER,
        "cases": [{"basis": text, "check": "redelivery", "expected": "one"}],
        "gaps": [],
    }

    def generate(config: Any, key: Any, messages: Any) -> Any:
        calls.append("model")
        assert json.loads(messages[1]["content"]) == {"requirement": text}
        return json.dumps(data), {"model": "unit"}

    monkeypatch.setattr(review, "completion", generate)
    req = review.IntentInput(requirement=text)
    preview = review.plan_intent(req, ctx)
    assert not calls
    req.approved_digest = preview["digest"]
    suggestion = review.plan_intent(req, ctx)
    assert calls == ["reserve", "model"]
    monkeypatch.setattr(accept, "ask_model", lambda _: suggestion)
    assert accept.propose(shop, text, True)["driver"] == DRIVER
    suggestion["result"]["gaps"] = ["missing scope"]
    with pytest.raises(ValueError):
        accept.propose(shop, text, True)
    data["cases"][0]["basis"] = "invented"
    with pytest.raises(HTTPException) as error:
        review.plan_intent(req, ctx)
    assert error.value.status_code == 502
