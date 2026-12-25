import hashlib
import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from testos_cli import engine_store as store
from testos_k6.runner import selected_binary


@pytest.mark.skipif(not os.getenv("K6_BIN"), reason="Local k6 required")
def test_local_distribution(tmp_path, monkeypatch):
    binary = Path(os.environ["K6_BIN"])
    source = tmp_path / "catalog"
    version = "2.4.0"
    pin = "6b68dbae8de12ae761da8722f1a182ee3ff47fe68e829b89e74a2796ded83fcb"
    if store.digest(binary) != pin:
        pytest.skip("Different build from the local Windows distribution")
    (source / version).mkdir(parents=True)
    shutil.copyfile(binary, source / version / store.NAME)
    catalog = source / "catalog.json"
    catalog.write_text(json.dumps({version: pin}))
    base = tmp_path / "managed"
    monkeypatch.setenv("TESTOS_K6_HOME", str(base))
    monkeypatch.setenv("TESTOS_K6_CATALOG", str(catalog))
    req = dict(version=version, sha=pin)
    active = store.packages(base, dict(req, action="engine_install"))
    assert selected_binary() == active["executable"]
    store.packages(base, dict(req, action="engine_deactivate", active=version))
    store.packages(base, dict(req, action="engine_remove"))
    assert not (base / version).exists() and binary.is_file()


def test_busy_engine_retained(tmp_path, monkeypatch):
    base = tmp_path / "engine"
    binary = base / "1.0.0" / store.NAME
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"unchanged")
    pin = store.digest(binary)
    calls = []
    original = Path.unlink

    def busy(path, *args, **kwargs):
        if path != binary:
            return original(path, *args, **kwargs)
        calls.append(path)
        error = PermissionError("busy")
        error.winerror = 32
        raise error

    monkeypatch.setattr(Path, "unlink", busy)
    monkeypatch.setattr(store.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="仍在使用"):
        store.manage(base, dict(action="engine_remove", version="1.0.0", sha=pin),
                     tmp_path, {"1.0.0": pin})
    assert len(calls) == 6 and store.digest(binary) == pin


def test_engine_lifecycle(tmp_path, monkeypatch):
    base = tmp_path / "engine"
    source = tmp_path / "approved"
    catalog = source / "pins.json"
    monkeypatch.setenv("TESTOS_K6_CATALOG", str(catalog))
    monkeypatch.setenv("TESTOS_K6_HOME", str(base))
    pins = {}
    for version in ("1.0.0", "2.0.0"):
        folder = source / version
        folder.mkdir(parents=True)
        (folder / store.NAME).write_text(version)
        pins[version] = hashlib.sha256(version.encode()).hexdigest()
    catalog.write_text(json.dumps(pins))

    def change(action, version, active=None):
        return store.packages(base, dict(
            action="engine_" + action, version=version, sha=pins[version], active=active
        ))

    def probe(args, **kw):
        assert args[1:] == ["version"]
        return SimpleNamespace(stdout="k6 v" + args[0].read_text())

    monkeypatch.setattr(store.subprocess, "run", probe)
    a, b = pins
    assert change("install", a)["executable"] == selected_binary()
    with pytest.raises(ValueError):
        change("install", b)
    assert change("install", b, a)["previous"] == a
    assert change("rollback", a, b)["active"] == a
    with pytest.raises(ValueError):
        change("remove", a, a)
    change("remove", b, a)
    change("deactivate", a, a)
    with pytest.raises(ValueError):
        selected_binary()
    change("remove", a)
    assert not (base / a).exists() and not (base / b).exists()
    (source / a / store.NAME).write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        change("install", a)
    assert not (base / a).exists()
