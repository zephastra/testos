"""Use TESTOS_CORRELATION_IMAGE with a cached Redis image to exercise the real ACL reader."""

import json
import os
import runpy
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

import pytest
from test_agent_review import review, suggest
from test_agent_review import service as service_fixture
from test_journey import draft, exercise_mcp
from testos_cli import agent_memory, observer_plugins, redis_reader
from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner

service = service_fixture
Q = "testos:batch"
C = "testos:value"


@pytest.fixture(scope="module")
def backend():
    image = os.getenv("TESTOS_CORRELATION_IMAGE")
    if image:
        server = runpy.run_path(str(Path(__file__).parents[2] / "scripts/check-redis.py"))["server"]
        with server(image) as connection:
            yield connection
    else:
        yield None, 11111, "synthetic"


@pytest.fixture
def linked(service, tmp_path, monkeypatch, backend):
    link, fx, state = service
    state["bad"] = False
    db, port, reader = backend
    values = {}
    threads = []

    @contextmanager
    def fake(root, cfg):
        yield lambda: values[cfg.key]

    if db is None:
        monkeypatch.setattr(redis_reader, "connect", fake)

    def reset():
        if db is None:
            values.update({Q: [], C: b"empty"})
        else:
            db.delete(Q)
            db.set(C, "empty")

    reset()

    def deliver(fault):
        delay = {"delay": 0.12, "slow": 0.85}.get(fault, 0)
        time.sleep(delay)
        items = [dict(id="8" if fault == "other" else "7", elapsed_ms=1, success=True)]
        if fault == "missing":
            items.clear()
        if fault == "duplicate":
            items *= 2
        if fault != "open":
            items.append(dict(closed=True))
        encoded = [json.dumps(item).encode() for item in items]
        cache = b"wrong" if fault == "cache" else b"3"
        if db is None:
            values.update({C: cache, Q: encoded})
        else:
            db.set(C, cache)
            db.rpush(Q, *encoded)

    def publish(method):
        if method == "POST" and not state.get("omit") and state.get("fault") != "silent":
            thread = Thread(target=deliver, args=(state.get("fault"),))
            threads.append(thread)
            thread.start()
        if method == "DELETE" and state.get("fault") != "residue":
            reset()

    state["publish"] = publish
    state["reset"] = reset
    state["produce"] = deliver
    observer_plugins.manage(link.project, "install", "redis_observer")
    secret = tmp_path / "reader"
    secret.write_text(reader)
    for mode, key, options in [
        ("queue", Q, dict(submitted=["7"], limit_ms=650)),
        ("eventual", C, dict(initial="empty", expected="3")),
    ]:
        path = tmp_path / (mode + ".json")
        write(
            path,
            dict(
                mode=mode,
                user="reader",
                port=port,
                key=key,
                password_file=str(secret),
                deadline_ms=1600,
                **options,
            ),
        )
        res = CliRunner().invoke(
            app, ["setup-redis", str(path), "--connection", str(link.root)], input="y\n"
        )
        assert res.exit_code == 0, res.output
    path = draft(link)
    body = read(path)
    body["steps"][0]["correlate"] = dict(response="id", effect=1, column="num", cache_column="qty")
    path.write_text(json.dumps(body))
    yield service
    for thread in threads:
        thread.join()
    reset()


def approve(link):
    proposal = suggest(link, objective="journey")
    assert proposal.get("observations") == ["queue", "eventual"], proposal
    review(link, ["outputs", "y", "y", "y"])
    assert link.inspect()["state"] == "AVAILABLE"


@pytest.mark.parametrize(
    ("fault", "gate", "reason"),
    [
        ("delay", "PASS", None),
        ("omit", "BLOCK", "database"),
        ("missing", "BLOCK", "delivery_mismatch"),
        ("other", "BLOCK", "delivery_mismatch"),
        ("duplicate", "BLOCK", "delivery_mismatch"),
        ("cache", "BLOCK", "cache_mismatch"),
        ("slow", "BLOCK", "delivery_late"),
        ("open", "INCONCLUSIVE", "batch_not_closed"),
        ("silent", "INCONCLUSIVE", "batch_not_closed"),
        ("residue", "INCONCLUSIVE", None),
        ("stale", "INCONCLUSIVE", "baseline_unavailable"),
    ],
)
def test_chain(linked, fault, gate, reason, tmp_path):
    link, fx, state = linked
    state.update(fault=fault, omit=fault == "omit")
    approve(link)
    if fault == "stale":
        state["produce"]("stale")
    report = link.run()
    stage = report["stages"][0]
    row = stage["steps"][0]
    print(json.dumps(dict(case=fault, gate=report["gate"], step=row, recovery=stage["recovery"])))
    assert report["gate"] == gate and row.get("reason") == reason
    export(link, tmp_path / "first.json", report)
    assert len(state["log"]) == (0 if fault == "stale" else 4 if not reason else 1)
    assert all(s not in json.dumps(report) for s in (Q, C, "things", "qty", "empty"))
    assert fx.matches() == (fault not in ("open", "silent"))
    if fault == "duplicate":
        assert row["correlation"]["duplicates"] == 1
    if fault == "other":
        assert row["correlation"]["missing"] == 1
    if fault in ("stale", "delay"):
        assert not fx.pending.exists()
        return
    assert fx.pending.exists() and link.propose_retest()["state"] == "RECOVERY_REQUIRED"
    digest = fx.recover("")["digest"]
    if fault not in ("silent", "omit"):
        with pytest.raises(ValueError):
            fx.recover(digest)
    state["reset"]()
    fx.recover(digest)
    assert not fx.pending.exists() and fx.matches()
    if fault == "duplicate":
        state["fault"] = "delay"
        (link.project / "code.py").write_text("def changed(): return 2")
        assert suggest(link, "propose_retest")["state"] == "NEEDS_APPROVAL"
        review(link, ["y"])
        assert link.inspect()["previous"] == report["receipt"]
        after = link.run()
        assert after["gate"] == "PASS", after
        file = tmp_path / "pair.json"
        export(link, file, after)
        pair = read(file)
        assert pair["previous"]["flow"]["gate"] == "BLOCK"
        assert pair["current"]["flow"]["gate"] == "PASS"
        pair["previous"]["flow"]["gate"] = "PASS"
        file.write_text(json.dumps(pair))
        assert (
            CliRunner()
            .invoke(app, ["verify-journey", str(file), "--receipt", after["receipt"]])
            .exit_code
            != 0
        )
        history, _ = agent_memory.review(link)
        assert history["regressions"][0]["failure"] == report["receipt"]
        assert after["retest_delta"]["implementation_changed"]
        assert after["retest_delta"]["newly_observed"] == [2, 3, 4]
        assert after["retest_delta"]["changes"][0]["step"] == 1
        assert report["diagnostic"]["observations"]["duplicates"] == 1
        assert history["behavior_baselines"][0]["receipt"] == after["receipt"]
        state["fault"] = "duplicate"
        suggest(link, "propose_retest")
        review(link, ["y"])
        link.inspect()
        again = link.run()
        assert again["gate"] == "BLOCK"
        assert again["behavior"]["baseline"] == after["receipt"]
        assert "delivery" in again["behavior"]["changes"][0]["fields"]
        state["reset"]()
        fx.recover(fx.recover("")["digest"])
        assert link.inspect_project()["history"]["failure_patterns"][0]["reopened"] == 1
        assert fx.matches()


def export(link, file, report):
    cli = CliRunner()
    result = cli.invoke(app, ["export-journey", str(file), "--connection", str(link.root)])
    assert result.exit_code == 0, (result.output, result.exception)
    assert all(
        w not in file.read_text()
        for w in ("127.0.0.1", "things", Q, C, "code.py", "spec.md", "password_file", "qty")
    )
    verify = cli.invoke(app, ["verify-journey", str(file), "--receipt", report["receipt"]])
    assert verify.exit_code == 0 and json.loads(verify.output)["gate"] == report["gate"]
    assert cli.invoke(app, ["verify-journey", str(file), "--receipt", "b" * 64]).exit_code != 0


@pytest.mark.skipif(not os.getenv("TESTOS_CORRELATION_IMAGE"), reason="Needs disposable Redis")
def test_linked_mcp(linked, tmp_path):
    link, _, state = linked
    state["fault"] = "duplicate"
    exercise_mcp(linked, linked=True)
    file = tmp_path / "verified-pair.json"
    result = link.result()
    export(link, file, result)
    print(json.dumps(dict(mcp=result["receipt"], comparison=result["retest_delta"])))
    if dest := os.getenv("TESTOS_CORRELATION_EXPORT"):
        write(Path(dest), read(file))


@pytest.mark.parametrize("late", [False, True])
def test_parallel_with_stability(linked, late, tmp_path):
    from threading import Barrier, Timer

    link, fx, state = linked
    path = link.project / "testos-journey.json"
    body = read(path)
    body["steps"][0]["stable_ms"] = 400
    body["steps"][1].update(workers=2, conflicts=0)
    path.write_text(json.dumps(body))
    state["wait"] = Barrier(2, timeout=4)
    delayed = Timer(0.2, state["produce"], args=("duplicate",))
    if late:
        publish = state["publish"]

        def change(method):
            publish(method)
            if method == "POST":
                delayed.start()

        state["publish"] = change
    approve(link)
    result = link.run()
    rows = result["stages"][0]["steps"]
    export(link, tmp_path / "parallel.json", result)
    if late:
        delayed.join()
        assert result["gate"] == "BLOCK" and len(state["log"]) == 1
        assert rows[0]["reason"] == "receipt_drift"
        state["reset"]()
    else:
        assert result["gate"] == "PASS" and len(state["log"]) == 5
        assert rows[0]["correlation"]["stable_observed_ms"] >= 400
        assert rows[1]["batch"]["overlap_ns"] > 0
        assert fx.matches()


@pytest.mark.parametrize("actual,expected", [(False, "BLOCK"), (True, "PASS")])
def test_conflict_contract(linked, actual, expected, tmp_path):
    from threading import Barrier

    link, fx, state = linked
    path = link.project / "testos-journey.json"
    body = read(path)
    body["steps"][1].update(workers=2, conflicts=1)
    path.write_text(json.dumps(body))
    state.update(wait=Barrier(2, timeout=4), reject_duplicate=actual)
    approve(link)
    result = link.run()
    row = result["stages"][0]["steps"][1]
    assert result["gate"] == expected, row
    assert row["batch"]["overlap_ns"] > 0
    if actual:
        assert sorted(c["http_status"] for c in row["calls"]) == [200, 409]
        assert fx.matches()
    else:
        assert row["reason"] == "conflict_count" and len(state["log"]) == 3
        state["reset"]()
    export(link, tmp_path / "conflicts.json", result)


def test_guard_drift(linked):
    link, fx, state = linked
    state["fault"] = "cache"
    approve(link)
    assert link.run()["gate"] == "BLOCK"
    state["reset"]()
    path = next(fx.folder.glob("*.guard.json"))
    old = path.read_bytes()
    path.write_text("{}")
    with pytest.raises(ValueError):
        fx.recover("")
    assert fx.pending.exists()
    path.write_bytes(old)
    fx.recover(fx.recover("")["digest"])


def test_mismatch(linked):
    link, fx, state = linked
    path = link.project / "testos-journey.json"
    data = read(path)
    data["steps"][0]["correlate"]["column"] = "qty"
    path.write_text(json.dumps(data))
    assert suggest(link, objective="journey")["status"] == "NEEDS_INPUT"
    assert not state["log"] and fx.matches()
