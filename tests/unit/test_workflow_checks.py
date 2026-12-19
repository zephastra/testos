import json
from pathlib import Path

import pytest
from testos_cli import project_checks as checks
from testos_cli.project_scan import fingerprint, scan


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "evidence"))
    folder = tmp_path / "checkout"
    folder.mkdir()
    (folder / "sample.py").write_text(
        "raise RuntimeError('never imported')\ndef eligible(x): return x >= 7\n"
    )
    private = folder / ".git" / "testos-agent"
    private.mkdir(parents=True)
    rule = dict(
        criterion="Must exceed seven",
        function="eligible",
        comparison=">",
        threshold=7,
        examples=[6, 7, 8],
    )
    (private / "acceptance.json").write_text(json.dumps(rule))
    (private / "policy.json").write_text(
        json.dumps(dict(source="sample.py", root=str(folder), rule=rule))
    )
    return folder


def describe(root):
    files = {}
    return checks.describe(root, scan(root, inventory=files), files)


@pytest.mark.parametrize(("expression", "expected"), [("x*4", 12), ("x-2", 1), ("x+7", 10)])
def test_integer_examples_do_not_infer_approval(root, expression, expected):
    (root / "sample.py").write_text(
        "raise Exception()\ndef convert(x): return " + expression + "\n"
    )
    view = describe(root)
    target = view["targets"][0]
    assert target["result"] == "integer"
    req = dict(
        method="examples", target=target, snapshot=view["snapshot"], requirement="agreed value"
    )

    def evaluate(value):
        plan, files = checks.prepare(
            root, dict(req, cases=[dict(input=3, expected=value, basis="agreed")])
        )
        return checks.run(root, plan, files, fingerprint(plan))

    assert evaluate(expected)["gate"] == "INCONCLUSIVE"
    assert evaluate(expected + 1)["gate"] == "BLOCK"
    with pytest.raises(ValueError):
        evaluate(True)


def test_approval_and_independent_failure(root):
    view = describe(root)
    req = dict(method="saved", saved=view["saved"], snapshot=view["snapshot"])
    plan, files = checks.prepare(root, req)
    key = fingerprint(plan)
    with pytest.raises(ValueError):
        checks.run(root, plan, files, "wrong")
    one = checks.run(root, plan, files, key)
    assert one["gate"] == "BLOCK"
    assert one["rows"][1] == dict(input=7, expected=False, actual=True)
    two = checks.run(root, plan, files, key)
    assert one["path"] != two["path"]
    assert json.loads(Path(one["path"]).read_bytes())["definition"] == plan
    (root / ".git" / "testos-agent" / "acceptance.json").write_text("{}")
    assert describe(root)["saved"] is None
    with pytest.raises(ValueError):
        checks.prepare(root, req)


def test_snapshot_syntax_and_missing_evidence(root):
    req = dict(method="syntax", snapshot=describe(root)["snapshot"])
    plan, files = checks.prepare(root, req)
    assert checks.run(root, plan, files, fingerprint(plan))["gate"] == "CHECKED"
    (root / "sample.py").write_text("def eligible(x): return x > 7\n")
    with pytest.raises(ValueError):
        checks.prepare(root, req)
    fresh = describe(root)
    plan, files = checks.prepare(
        root, dict(method="saved", saved=fresh["saved"], snapshot=fresh["snapshot"])
    )
    assert checks.run(root, plan, files, fingerprint(plan))["gate"] == "PASS"
    plan["incomplete"] = True
    assert checks.run(root, plan, files, fingerprint(plan))["gate"] == "INCONCLUSIVE"
    (root / "sample.py").write_text("def broken(:")
    view = describe(root)
    assert not view["targets"] and not view["saved"]
    plan, files = checks.prepare(root, dict(method="syntax", snapshot=view["snapshot"]))
    assert checks.run(root, plan, files, fingerprint(plan))["gate"] == "BLOCK"


def test_model_draft_is_scoped_and_does_not_approve(root):
    view = describe(root)
    req = dict(
        method="examples",
        target=view["targets"][0],
        snapshot=view["snapshot"],
        requirement="Must exceed seven",
    )
    draft, _ = checks.prepare(root, req)

    def generate(payload, digest):
        assert payload == dict(requirement="Must exceed seven", probes=[6, 7, 8])
        if not digest:
            return dict(digest="preview")
        assert digest == "preview"
        return dict(result=dict(cases=[dict(check="[8]", expected="true", basis="exceed seven")]))

    preview = checks.model_draft(draft, generate, None)
    response = checks.model_draft(draft, generate, preview["digest"])
    plan, files = checks.prepare(root, {**req, **response})
    assert checks.run(root, plan, files, fingerprint(plan))["gate"] == "INCONCLUSIVE"
    for invalid in [dict(expected=1), dict(input=True), dict(input=99), dict(basis="changed")]:
        with pytest.raises(ValueError):
            checks.prepare(root, dict(**req, cases=[{**response["cases"][0], **invalid}]))
