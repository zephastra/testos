"""Offline upgrade fixtures. No user settings, public endpoints or installer execution."""

import hashlib
import json
import sys
from pathlib import Path

import httpx
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from testos_cli import agent_profiles, connection
from testos_cli import desktop_update as app

fetch_latest = app.latest


@pytest.fixture
def release(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(app, "PUBLIC", key.public_key().public_bytes_raw().hex())
    base = tmp_path / "Programs/TestOS/TestOS-Local-123"
    base.mkdir(parents=True)
    (base / ".testos-package").touch()
    (base / "version.txt").write_text(app.VERSION)
    (base.parent / "TestOS-Manage.exe").touch()
    p = dict(
        schema=1,
        channel="alpha",
        platform="windows-x64",
        version="0.2.0-alpha.10",
        size=4,
        sha256=hashlib.sha256(b"demo").hexdigest(),
        notes="Release",
    )

    def sign(**values):
        obj = dict(p, **values)
        return dict(payload=obj, signature=key.sign(app.canonical(obj)).hex())

    monkeypatch.setattr(app, "latest", sign)

    def call(action, **values):
        return app.update(dict(action=action, **values), tmp_path, base)

    return call, sign, base


def test_envelope(release):
    _, sign, _ = release
    forged = sign()
    forged["payload"]["notes"] = "Other"
    with pytest.raises(InvalidSignature):
        app.verify(forged)
    for change in (
        dict(channel="stable"),
        dict(version="../payload"),
        dict(size=-1),
        dict(url="x"),
        dict(platform="other"),
        dict(schema=2),
    ):
        with pytest.raises(ValueError):
            app.verify(sign(**change))
    assert not app.available(app.verify(sign(version="0.2.0-alpha.1")))
    assert not app.available(app.verify(sign(version=app.VERSION)))


def test_daily_defer_and_offline(release, monkeypatch, tmp_path):
    call, sign, _ = release
    assert call("startup")["notify"]
    assert not call("defer")["notify"]

    def offline():
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(app, "latest", offline)
    assert not call("startup")["notify"]
    with pytest.raises(httpx.ConnectError):
        call("check")
    assert call("status")["offer"] == sign()["payload"]
    call("preferences", auto=False, background=False)
    monkeypatch.setattr(app.time, "time", lambda: 3500000000)
    assert call("startup")["auto"] is False
    assert not app.update({"action": "startup"}, tmp_path, tmp_path)["managed"]


def test_signature_before_start_and_busy(release, monkeypatch, tmp_path):
    call, sign, _ = release
    p = call("check")["offer"]
    version = p["version"]
    started = []
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: started.append(args))

    def get(url, limit, dest):
        assert url == app.asset(version, app.filename(version)) and limit == 4
        dest.write_bytes(b"demo")

    monkeypatch.setattr(app, "fetch", get)
    assert call("download", version=version)["ready"]
    path = tmp_path / "TestOS/updates" / app.filename(version)
    args = dict(version=version, parent=1, confirmed=True)
    with pytest.raises(ValueError):
        call("install", **dict(args, confirmed=False))
    with pytest.raises(ValueError):
        call("install", **dict(args, version=app.VERSION))

    def busy(*args):
        raise RuntimeError("busy")

    monkeypatch.setattr(app, "ensure_idle", busy)
    with pytest.raises(RuntimeError):
        call("install", **args)
    monkeypatch.setattr(app, "ensure_idle", lambda *args: None)
    path.write_bytes(b"fake")
    with pytest.raises(ValueError):
        call("install", **args)
    assert not started
    path.write_bytes(b"demo")
    assert call("install", **args)["restart"]
    assert started == [[str(path), "--upgrade", "1"]]
    assert call("rollback", parent=1, confirmed=True)["restart"]
    assert started[1][1:] == ["--rollback", "1"]


def test_github_only_and_invalid_feed(release, monkeypatch):
    monkeypatch.setattr(app, "latest", fetch_latest)
    _, sign, _ = release
    chosen = sign()

    def get(url, limit):
        if "api.github.com" in url:
            return json.dumps(
                [
                    dict(
                        tag_name="v0.2.0-alpha.10",
                        draft=False,
                        prerelease=True,
                        assets=[dict(name="alpha.json")],
                    )
                ]
            ).encode()
        assert url == app.asset("0.2.0-alpha.10", "alpha.json")
        return json.dumps(chosen).encode()

    monkeypatch.setattr(app, "fetch", get)
    assert app.latest() == chosen
    chosen["signature"] = "00" * 64
    with pytest.raises(InvalidSignature):
        app.latest()


def test_migrate_profiles_without_overwriting(release, tmp_path, monkeypatch, capsys):
    _, _, base = release
    root = tmp_path / "assistant connection"
    connection.start(root, None)
    original = (root / "codex.toml").read_bytes()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    launcher = base.parent / "TestOS-MCP.exe"
    launcher.touch()
    program = base / "runtime/python.exe"
    program.parent.mkdir()
    program.touch()
    monkeypatch.setattr(sys, "executable", str(program))
    assert agent_profiles.installed_launcher() == launcher
    for _ in range(2):
        connection.setup(connection=root)
        data = json.loads(capsys.readouterr().out)
        profile = json.loads((root / data["snippets"]["workbuddy"]).read_text("utf8"))[
            "mcpServers"
        ]["testos"]
        assert Path(profile["command"]) == launcher
        assert profile["args"] == [str(root), connection.operator(root).pin]
    assert (root / "codex.toml").read_bytes() == original


def test_github_asset_transport_fallback(release, monkeypatch, tmp_path):
    _, sign, _ = release
    signed = sign()
    version = signed["payload"]["version"]
    setup = app.filename(version)
    api = f"https://api.github.com/repos/{app.REPO}/releases"
    manifest = dict(name="alpha.json", state="uploaded", id=1)
    package = dict(name=setup, state="uploaded", id=2)
    row = dict(tag_name="v" + version, draft=False, prerelease=True, assets=[manifest, package])

    def get(url, limit, dest=None):
        if url == api + "?per_page=30":
            return json.dumps([row]).encode()
        if url == api + "/tags/v" + version:
            return json.dumps(row).encode()
        if url.startswith("https://github.com/"):
            if dest:
                dest.write_bytes(b"incomplete")
            raise httpx.ReadTimeout("timeout")
        if url == api + "/assets/1":
            return json.dumps(signed).encode()
        assert url == api + "/assets/2" and not dest.exists()
        dest.write_bytes(b"demo")
        return b""

    monkeypatch.setattr(app, "fetch", get)
    assert fetch_latest() == signed
    assert app.download(tmp_path, app.verify(signed)).read_bytes() == b"demo"
    signed["signature"] = "00" * 64
    with pytest.raises(InvalidSignature):
        fetch_latest()
    manifest["id"] = True
    with pytest.raises(ValueError, match="Unexpected release asset"):
        fetch_latest()
    row["assets"].append(manifest)
    with pytest.raises(ValueError):
        fetch_latest()


def test_fallback_must_use_octet_stream_and_allowlisted_redirect(monkeypatch):
    original = httpx.Client

    def reply(request):
        assert request.headers["accept"] == "application/octet-stream"
        return httpx.Response(302, headers={"location": "https://example.invalid/file"})

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(**kw, transport=httpx.MockTransport(reply))
    )
    with pytest.raises(ValueError, match="Unexpected update location"):
        app.fetch(f"https://api.github.com/repos/{app.REPO}/releases/assets/1", 65536)


@pytest.mark.parametrize("timeout,limit,error", [(True, 5, TimeoutError), (False, 2, ValueError)])
def test_transfer_timeout_is_distinct_from_bad_size(monkeypatch, tmp_path, timeout, limit, error):
    original = httpx.Client

    def reply(request):
        return httpx.Response(200, stream=httpx.ByteStream(b"demo"))

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(**kw, transport=httpx.MockTransport(reply))
    )
    from types import SimpleNamespace

    clock = iter([0, 3601 if timeout else 1])
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    with pytest.raises(error):
        app.fetch(app.asset(app.VERSION, "test.exe"), limit, tmp_path / "part")
