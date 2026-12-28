import json

import pytest
from testos_cli import agent_plan, local_api, state_check
from testos_cli.local_retest import write


def test_possible_moves_never_cancel_changes(tmp_path):
    from testos_cli.agent_kit import public

    for tree, name in [("before", "secret-old"), ("after", "secret-new")]:
        folder = tmp_path / tree
        folder.mkdir()
        (folder / name).write_bytes(b"abc")
    plan = tmp_path / "plan.json"
    write(plan, dict(format="state-check/1", reference="before", candidate="after"))
    proof = tmp_path / "proof"
    report = state_check.perform(plan, proof, state_check.perform(plan, proof)["digest"])
    summary = public(report)
    assert summary["possible_moves"] == 1 and report["gate"] == "BLOCK"
    assert "secret" not in json.dumps(summary)
    assert summary["files"]["removed"] == summary["files"]["added"] == 1


def test_required_paths_and_bounds():
    inner = dict(
        type="object",
        required=["age", "items", "name"],
        properties={
            "age": dict(type="integer", minimum=1),
            "items": dict(type="array", minItems=1, maxItems=2),
            "name": dict(type="string", maxLength=4),
        },
    )
    schema = dict(type="object", required=["detail"], properties={"detail": inner})
    op = {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}
    doc = {"openapi": "3.0.0", "paths": {"/check": {"get": op}}}
    proposal = local_api.draft(doc)
    plan = agent_plan.Plan.model_validate(
        dict(
            format="agent-plan/1", api=dict(origin="http://127.0.0.1:9001", steps=proposal["steps"])
        )
    )
    step = plan.api.steps[0]
    assert not local_api.mismatches(step, dict(detail=dict(age=1, items=[1], name="a")), {})
    fails = local_api.mismatches(step, dict(detail=dict(age=True, items=[], name="abcdef")), {})
    assert fails == ["type:detail.age", "minimum:detail.items", "maximum:detail.name"]
    report = agent_plan.summarize(
        "api", dict(gate="BLOCK", steps=[dict(step=1, status="BLOCK", failures=fails)]), plan
    )
    assert "detail" not in json.dumps(report) and len(report["steps"][0]["failures"]) == 3
    inner["required"].append("secret")
    inner["properties"]["secret"] = dict(type="string")
    assert local_api.draft(doc)["steps"] == []
    assert "bounds" not in local_api.Get(path="/a", fields={"x": "integer"}).model_dump()


@pytest.mark.parametrize(
    "right,kind", [(b"abc", "truncated"), (b"abcdefg", "appended"), (b"abcXef", "modified")]
)
def test_file_offsets(tmp_path, right, kind):
    for tree, value in (("good", b"abcdef"), ("out", right)):
        (tmp_path / tree).mkdir()
        (tmp_path / tree / "artifact").write_bytes(value)
    path = tmp_path / "testos.json"
    write(path, dict(format="state-check/1", reference="good", candidate="out"))
    folder = tmp_path / "proof"
    actual = state_check.perform(path, folder, state_check.perform(path, folder)["digest"])
    assert actual["gate"] == "BLOCK"
    detail = actual["facts"]["file_details"][0]
    assert detail["change"] == kind and detail["first_difference"] == (
        6 if kind == "appended" else 3
    )
    assert "abc" not in json.dumps(detail)
    state_check.verified(folder, actual["digest"])
