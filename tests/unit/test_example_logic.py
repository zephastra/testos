import json
from pathlib import Path

import pytest
from testos_cli import project_checks as checks
from testos_cli.project_scan import fingerprint, scan


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "evidence"))
    folder = tmp_path / "fixture"
    folder.mkdir()
    return folder


def request_for(project, cases):
    files = {}
    view = checks.describe(project, scan(project, inventory=files), files)
    return dict(
        snapshot=view["snapshot"],
        target=view["logic"][0],
        method="logic",
        raw=json.dumps(cases),
        requirement="Independent rule",
    )


def run(project, cases):
    plan, files = checks.prepare(project, request_for(project, cases))
    result = checks.run(project, plan, files, fingerprint(plan))
    stored = json.loads(Path(result["path"]).read_text(encoding="utf-8"))
    assert stored["definition"] == plan
    return result


def test_branch_finite_range_and_weak_sample(project):
    (project / "data.py").write_text(
        "raise RuntimeError('must not import')\n"
        "def accepts(profile, tags, minimum):\n"
        "    \"Check the active profile before reading tags.\"\n"
        "    if not profile['active']: return False\n"
        "    return len(tags) > minimum and tags[0] == 'ok'\n"
    )
    valid = [{"active": True}, ["ok", "z"], 0]
    weak = run(project, [dict(args=valid, expected=True)])
    assert weak["logic"]["survived"] == 1
    assert weak["logic"]["observed"] == 1
    strong = run(
        project,
        [
            dict(args=valid, expected=True, range=[2, 0, 1]),
            dict(args=[*valid[:2], 2], expected=False),
            dict(args=[{"active": False}, [], 0], expected=False),
        ],
    )
    assert strong["gate"] == "INCONCLUSIVE" and len(strong["rows"]) == 4
    assert strong["logic"] == dict(branches=2, observed=2, mutations=2, killed=2)
    assert strong["plan"] != weak["plan"]


def test_counterexample_missing_key_and_no_mutation(project):
    (project / "data.py").write_text("def allow(p, m): return p['v'] >= m\n")
    r = run(project, [dict(args=[{}, 1], expected=True), dict(args=[{"v": 1}, 1], expected=False)])
    assert r["gate"] == "BLOCK" and r["rows"][1]["result"] == "MISMATCH"
    assert r["rows"][0]["result"] == "UNVERIFIED" and "actual" not in r["rows"][0]
    assert "killed" not in r["logic"]
    absent = run(project, [dict(args=[{}, 1], expected=True)])
    assert absent["gate"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    "file, source",
    [
        ("logic.ts", "export function larger(a:number,b:number):boolean {return a >= b;}"),
        ("logic.js", "function larger(a,b){ return a >= b; }"),
        ("logic.py", "def larger(a,b): return a >= b\n"),
    ],
)
def test_cross_language_counterexample_and_approval(project, file, source):
    path = project / file
    path.write_text(source)
    cases = [dict(args=[1, 1], expected=False)]
    r = run(project, cases)
    assert r["gate"] == "BLOCK" and r["rows"][0]["actual"] is True
    req = request_for(project, [dict(args=[1, 1], expected=True)])
    plan, files = checks.prepare(project, req)
    with pytest.raises(ValueError):
        checks.run(project, plan, files, r["plan"])
    path.write_text(source.replace(">=", ">"))
    with pytest.raises(ValueError):
        checks.prepare(project, req)
    fixed = run(project, cases)
    assert fixed["gate"] == "INCONCLUSIVE" and fixed["logic"]["killed"] == 1
    assert Path(r["path"]).read_bytes() != Path(fixed["path"]).read_bytes()


@pytest.mark.parametrize(
    "source",
    [
        "def bad(x): return open(x)",
        "def bad(x): return x if True else globals()",
        "def bad(x): return x.__class__",
        "def bad(x): return x ** 999999",
        "def bad(x): return secret",
        "def bad(x): return x\ndef bad(x): return 0",
        "@decorate\ndef bad(x): return x",
    ],
)
def test_never_offer_unsafe_expressions(project, source):
    (project / "data.py").write_text(source)
    (project / "a.js").write_text("function bad(a) { return a+1; } doSomething();")
    files = {}
    assert not checks.describe(project, scan(project, inventory=files), files)["logic"]


@pytest.mark.parametrize(
    "invalid",
    [
        "[]",
        '[{"args":[1],"expected":true,"expected":false}]',
        '[{"args":[1],"expected":1,"range":[0,0,32]}]',
        '[{"args":[1],"expected":1,"range":[0,0,1]},{"args":[1],"expected":2}]',
        '[{"args":["password"],"expected":false}]',
        '[{"args":[0,1],"expected":true}]',
        '[{"args":[1],"expected":NaN}]',
        '[{"args":[1],"expected":1,"code":"bad"}]',
    ],
)
def test_invalid_data_rejected_before_approval(project, invalid):
    (project / "a.py").write_text("def f(a): return a\n")
    with pytest.raises(ValueError):
        checks.prepare(project, dict(request_for(project, []), raw=invalid))


def test_no_boolean_integer_confusion_or_large_intermediates(project):
    (project / "a.py").write_text("def f(x): return x * x\n")
    result = run(project, [dict(args=[1], expected=True), dict(args=[2**40], expected=1)])
    assert [r["result"] for r in result["rows"]] == ["MISMATCH", "UNVERIFIED"]
