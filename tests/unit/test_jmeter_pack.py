"""External JTL producer and the same data-only SDK contract used by TestOS."""

import json
import runpy
from pathlib import Path

import pytest
from testos_cli import check_pack, trace_check

convert = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/jmeter_pack.py"))[
    "convert"
]
HEADER = "label,elapsed,success,URL\n"
PROFILE = {"workload": "f" * 64, "counts": {"private sampler": 20}, "growth_percent": 10}


def files(root, rows):
    profile, base, actual = (root / name for name in ["profile.json", "base.jtl", "actual.jtl"])
    profile.write_text(json.dumps(PROFILE))
    base.write_text(HEADER + "private sampler,100,true,private\n" * 20)
    actual.write_text(HEADER + rows)
    return profile, base, actual, root / "draft"


@pytest.mark.parametrize(
    "time,flag,gate", [(110, "true", "PASS"), (111, "true", "BLOCK"), (90, "false", "BLOCK")]
)
def test_jtl(tmp_path, time, flag, gate):
    rows = f"private sampler,{time},{flag},private\n" * 19 + "private sampler,500,true,private\n"
    paths = files(tmp_path, rows)
    report = convert(*paths)
    assert report["execution"] == "NOT_RUN" and not report["workload_verified"]
    root = paths[-1]
    rule = check_pack.manifest(root).checks[0]
    sample = json.loads(check_pack.file(root, 1).read_bytes())
    assert sample["p95_us"] == time * 1000
    scope = check_pack.capability(rule)
    assert trace_check.verdict(scope, trace_check.observe(scope, rule.reference, sample)) == gate
    assert "private" not in str(report) + str(rule) + str(sample)
    with pytest.raises(FileExistsError):
        convert(*paths)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "private sampler,55,true,X\n" * 19,
        "unknown,100,true,X\n" * 20,
        "private sampler,0,true,X\n" * 20,
        "private sampler,7,unknown,X\n" * 20,
        "private sampler,7,true\n" * 20,
    ],
)
def test_missing_or_invalid_evidence(tmp_path, bad):
    paths = files(tmp_path, bad)
    with pytest.raises(ValueError):
        convert(*paths)
    assert not paths[-1].exists()


def test_bad_baseline_and_ambiguous_profile(tmp_path):
    profile, base, actual, dest = files(tmp_path, "private sampler,120,true,X\n" * 20)
    with pytest.raises(ValueError):
        convert(profile, base, base, dest)
    base.write_text(base.read_text().replace("true", "false", 1))
    with pytest.raises(ValueError):
        convert(profile, base, actual, dest)
    profile.write_text('{"growth_percent":0,' + json.dumps(PROFILE)[1:])
    with pytest.raises(ValueError, match="Duplicate"):
        convert(profile, base, actual, dest)
