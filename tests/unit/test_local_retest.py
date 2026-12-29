"""Grant boundaries and crash/replay behavior. No external client or requests."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from testos_cli import local_retest as rt

RID = "1" * 32
SHA = "2" * 64
PIN = "3" * 64


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    calls = []

    def verify(root, plan, approved, *, fixture, parent=None):
        if not approved:
            return {"digest": PIN}
        assert parent == {"id": RID, "sha": SHA} and approved == PIN
        calls.append(1)
        return dict(id="4" * 32, sha="5" * 64)

    monkeypatch.setattr(rt, "original", lambda root, rid, sha: (dict(plan=PIN), {}, ""))
    monkeypatch.setattr(rt, "verify", verify)
    monkeypatch.setattr(rt, "summary", lambda root, rid, sha: dict(id=rid, gate="PASS", plan=PIN))
    preview = rt.issue(tmp_path, RID, SHA, "")
    assert not calls and not (rt.home(tmp_path) / "retests").exists()
    with pytest.raises(ValueError):
        rt.issue(tmp_path, RID, SHA, "0" * 64)
    grant = rt.issue(tmp_path, RID, SHA, preview["approval_digest"])["grant"]
    return grant, rt.home(tmp_path) / "retests" / grant, calls


def test_concurrent_one_use(tmp_path, context):
    grant, folder, calls = context

    check = rt.status(tmp_path, RID, SHA, grant)
    assert check["state"] == "AVAILABLE" and check["gate"] == "INCONCLUSIVE"
    assert not calls and not (folder / "claimed.json").exists()

    def run(_):
        return rt.repeat(tmp_path, RID, SHA, grant)["gate"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, range(4)))
    assert results.count("PASS") == 1 and results.count("INCONCLUSIVE") == 3
    assert run(5) == "INCONCLUSIVE" and calls == [1]
    receipts = [rt.read(p) for p in folder.glob("*.json") if len(p.stem) == 32]
    assert len(receipts) == 5 and all(r["audit"] and r["record"] for r in receipts)


@pytest.mark.parametrize(
    "fault", ["expired", "rid", "sha", "tamper", "changed_plan", "unsafe_path"]
)
def test_reject_without_using_grant(tmp_path, context, monkeypatch, fault):
    grant, folder, calls = context
    auth = rt.read(folder / "approval.json")
    if fault == "tamper":
        auth["reason"] = "modified"
        (folder / "approval.json").write_text(json.dumps(auth))
    if fault == "expired":
        # Use one timestamp so that the approved lifetime is exact on high-resolution clocks.
        expired = datetime.now(UTC) - timedelta(minutes=1)
        approved = expired - timedelta(minutes=rt.MINUTES)
        auth.update(
            requested_at=approved.isoformat(),
            approved_at=approved.isoformat(),
            expires_at=expired.isoformat(),
        )
        grant = rt.fingerprint(auth)
        folder = folder.parent / grant
        folder.mkdir()
        rt.write(folder / "approval.json", auth)
        assert rt.status(tmp_path, RID, SHA, grant)["state"] == "EXPIRED"
    if fault == "changed_plan":
        monkeypatch.setattr(rt, "original", lambda *args: (dict(plan="7" * 64), {}, ""))
    if fault == "unsafe_path":
        grant = "../" + grant
    if fault in ("tamper", "unsafe_path"):
        with pytest.raises(ValueError):
            rt.repeat(tmp_path, RID, SHA, grant)
    else:
        rid = "8" * 32 if fault == "rid" else RID
        sha = "8" * 64 if fault == "sha" else SHA
        assert rt.repeat(tmp_path, rid, sha, grant)["gate"] == "INCONCLUSIVE"
    assert not calls and not (folder / "claimed.json").exists()


def test_missing_claim_does_not_reopen_existing_receipt(tmp_path, context):
    grant, folder, calls = context
    assert rt.repeat(tmp_path, RID, SHA, grant)["gate"] == "PASS"
    (folder / "claimed.json").rename(folder / "lost")
    state = rt.status(tmp_path, RID, SHA, grant)
    assert state["state"] == "CLAIMED_UNKNOWN" and state["checkpoint"] == "missing_claim"
    assert rt.repeat(tmp_path, RID, SHA, grant)["gate"] == "INCONCLUSIVE"
    assert calls == [1]


def test_consumption_survives_failure(tmp_path, context, monkeypatch):
    grant, folder, calls = context

    def fail(*args, **kwargs):
        calls.append(1)
        raise ValueError("simulated invalidation")

    monkeypatch.setattr(rt, "verify", fail)
    for _ in range(2):
        assert rt.repeat(tmp_path, RID, SHA, grant)["gate"] == "INCONCLUSIVE"
    assert (folder / "claimed.json").exists() and calls == [1]
    assert rt.status(tmp_path, RID, SHA, grant)["state"] == "FAILED"
    assert calls == [1]


def test_claim_without_receipt_is_never_replayed(tmp_path, context):
    grant, folder, calls = context
    auth = rt.HumanApproval.model_validate(rt.read(folder / "approval.json"))
    used = rt.consume_agent_approval(auth).model_dump(mode="json")
    rt.write(folder / "claimed.json", dict(invocation="a" * 32, approval=used))
    for _ in range(2):
        assert rt.status(tmp_path, RID, SHA, grant)["state"] == "CLAIMED_UNKNOWN"
    assert rt.repeat(tmp_path, RID, SHA, grant)["gate"] == "INCONCLUSIVE"
    assert not calls
    for bad in ("../a", "a" * 31, "a" * 33):
        (folder / "claimed.json").write_text(json.dumps(dict(invocation=bad, approval=used)))
        with pytest.raises(ValueError):
            rt.status(tmp_path, RID, SHA, grant)
    with pytest.raises(ValueError):
        rt.status(tmp_path, RID, "7" * 64, grant)


@pytest.mark.parametrize(
    "gate,recovery",
    [
        ("PASS", "UNCHANGED"),
        ("INCONCLUSIVE", "UNMANAGED"),
        ("BLOCK", "FAILED"),
        ("BLOCK", "NOT_STARTED"),
    ],
)
def test_requires_verified_failure(tmp_path, monkeypatch, gate, recovery):
    monkeypatch.setattr(rt, "summary", lambda *args: dict(gate=gate, recovery=recovery))
    with pytest.raises(ValueError):
        rt.issue(tmp_path, RID, SHA, "")


def test_mcp_binding_requires_original():
    pytest.importorskip("mcp")
    from testos_cli.mcp_server import create_server

    with pytest.raises(ValueError):
        create_server(project=Path("."), retest_grant="0" * 64)


@pytest.mark.parametrize("wrong", ["cycle", "plan", "nonfailure", "chain"])
def test_recheck_each_original(wrong, tmp_path, monkeypatch):
    from testos_cli import local_verification as local

    original = dict(id="a", plan=PIN, gate="BLOCK")
    middle = dict(id="b", plan=PIN, gate="BLOCK", original="a", original_sha="first")
    final = dict(id="c", plan=PIN, gate="PASS", original="b", original_sha="second")
    records = {("a", "first"): original, ("b", "second"): middle, ("c", "third"): final}
    if wrong == "cycle":
        original.update(original="c", original_sha="third")
    elif wrong == "plan":
        original["plan"] = "changed"
    elif wrong == "nonfailure":
        middle["gate"] = "INCONCLUSIVE"
    monkeypatch.setattr(local, "_read_one", lambda root, rid, sha: records[(rid, sha)])
    if wrong == "chain":
        assert local.summary(tmp_path, "c", "third") == final
    else:
        with pytest.raises(ValueError):
            local.summary(tmp_path, "c", "third")
