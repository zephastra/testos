from types import SimpleNamespace

import pytest
from testos_cli import project_checks, quick_performance, scan_session, static_hints
from testos_cli.project_scan import scan


def test_optional_scan_progress_and_malformed_status(tmp_path):
    with scan_session.session(tmp_path, None) as tick:
        assert tick is None
    assert not (tmp_path / "scan-status").exists()

    token = "b" * 32
    status, _ = scan_session.paths(tmp_path, token)
    status.write_text("[]", encoding="utf8")
    assert scan_session.poll(tmp_path, token, False) == {}


def test_scan_cancel(tmp_path):
    project = tmp_path / "demo"
    project.mkdir()
    for i in range(300):
        (project / f"file{i}.py").write_text("def f(x):return x>5")
    ignored = project / "node_modules"
    ignored.mkdir()
    (ignored / "ignored.py").write_text("pass")
    token = "a" * 32
    with (
        pytest.raises(ValueError, match="cancelled"),
        scan_session.session(tmp_path, token) as tick,
    ):

        def update(stage, count, skipped):
            if count == 30:
                assert scan_session.poll(tmp_path, token, True)["stage"] == "files"
                tick("stop", count)
            tick(stage, count, skipped)

        scan(project, progress=update)
    assert scan_session.poll(tmp_path, token, False) == {}
    assert scan(project)["files"] == 300
    with pytest.raises(ValueError):
        scan_session.poll(tmp_path, "../bad", True)


def test_hints(tmp_path):
    files = {"logic.py": b"def f(x):return x>1"}
    assert len(project_checks.targets(files)) == 1
    assert static_hints.advisory(files, tmp_path)["reused"] == 0
    assert static_hints.advisory(files, tmp_path)["reused"] == 1
    files["logic.py"] += b"\ndef f(x):return x>4"
    assert not project_checks.targets(files)
    assert static_hints.advisory(files, tmp_path)["reused"] == 0
    issues = static_hints.hints(b"def f(a=[]):\n return {1:3,1:4}\n a.append(1)")
    assert {key for _, key in issues} == {"unreachable", "mutable_default", "duplicate_key"}


def test_quick_rejects_changes(tmp_path, monkeypatch):
    exe = tmp_path / "k6.exe"
    exe.write_bytes(b"fixture")
    m = quick_performance
    monkeypatch.setattr(m.os, "environ", {})
    monkeypatch.setattr(m, "packages", lambda *_: {})
    monkeypatch.setattr(m.shutil, "which", lambda *_: str(exe))
    monkeypatch.setattr(
        m.K6Adapter,
        "probe",
        lambda _: SimpleNamespace(available=True, fingerprint="test", version="v2"),
    )
    q = dict(users=1, seconds=4, p95=500, errors=0, contains="ready")
    req = dict(op="quick_preview", url="http://127.0.0.1:8100/orders", quick=q)
    for url in (
        "http://remote.invalid:8100/",
        "http://127.0.0.1:80/",
        "http://127.0.0.1:8100/?q=x",
    ):
        with pytest.raises(ValueError):
            m.dispatch(tmp_path, dict(req, url=url))
    for key, value in (("users", 6), ("users", True), ("seconds", 31), ("errors", 100)):
        with pytest.raises(ValueError):
            m.dispatch(tmp_path, dict(req, quick={**q, key: value}))
    pin = m.dispatch(tmp_path, req)
    assert pin == m.dispatch(tmp_path, req)
    run = dict(req, op="quick_run", approved=pin["digest"])
    with pytest.raises(ValueError, match="changed"):
        m.dispatch(tmp_path, dict(run, quick=dict(q, users=2)))
    exe.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="changed"):
        m.dispatch(tmp_path, run)
    assert not (tmp_path / "quick-performance").exists()
