import json
from pathlib import Path

import pytest
from testos_driver_sdk.extensions import Extension, Preset


def test_extension_author_preserves_recipe_and_original_file(tmp_path: Path) -> None:
    kit = Extension("local.demo", "Mobile checks", "1.0.0")
    first: Preset = {"op": "browser", "mobile": True}
    kit.add("loaded", "页面数量", first, {"op": "measure", "field": "loaded"})
    first["mobile"] = False
    with pytest.raises(ValueError, match="Duplicate"):
        kit.add("loaded", "Other", first)
    target = tmp_path / "manifest.json"
    kit.write(target)
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["recipes"] == [
        {
            "id": "loaded",
            "name": "页面数量",
            "steps": [{"op": "browser", "mobile": True}, {"op": "measure", "field": "loaded"}],
        }
    ]
    with pytest.raises(FileExistsError):
        kit.write(target)


def test_extension_author_limits(tmp_path: Path) -> None:
    kit = Extension("testos.demo", "Reserved", "1.0.0")
    with pytest.raises(ValueError):
        kit.add("empty", "Empty")
    for i in range(16):
        kit.add(f"item{i}", "Probe", {"op": "get"})
    with pytest.raises(ValueError):
        kit.add("extra", "Extra", {"op": "get"})
    with pytest.raises(ValueError):
        kit.write(tmp_path / "reserved.json")
