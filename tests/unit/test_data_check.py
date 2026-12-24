import json
import shutil
from pathlib import Path

import pytest
from testos_cli import data_check, data_job
from testos_cli.main import app
from typer.testing import CliRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "data-checks"


def cli(*args, expected=0):
    r = CliRunner().invoke(app, list(map(str, args)))
    assert r.exit_code == expected, (r.output, r.exception)
    if expected != 2:
        return json.loads(r.stdout)


@pytest.fixture
def files(tmp_path):
    for name in (
        "export.json",
        "expected.csv",
        "wrong.csv",
        "expected.json",
        "api.json",
        "job.json",
        "input.csv",
        "summary.sh",
    ):
        shutil.copyfile(EXAMPLES / name, tmp_path / name)
    return tmp_path


def test_export_fault_retest_and_pin(files):
    args = ["data-check", files / "export.json", files / "fault"]
    proposal = cli(*args)
    assert proposal["status"] == "PREVIEW" and not (files / "fault").exists()
    fault = cli(*args, "--approve", proposal["digest"], expected=1)
    diff = fault["facts"]["difference"]
    assert diff["changed"] == 2 and diff["changed_by_column"] == [0, 2]
    assert diff["changed_output_rows"] == [1, 2]
    assert cli("data-result", files / "fault", fault["digest"])["gate"] == "BLOCK"
    cli(*args, "--approve", proposal["digest"], expected=2)
    (files / "wrong.csv").write_bytes(b"region,total\nB,30\nA,15\n")
    args[2] = files / "corrected"
    cli(*args, "--approve", proposal["digest"], expected=2)
    args.extend(["--previous", files / "fault", "--previous-sha", fault["digest"]])
    retry = cli(*args)
    passed = cli(*args, "--approve", retry["digest"])
    assert passed["gate"] == "PASS" and retry["parent"] == fault["digest"]
    assert passed["release"] == "UNDECIDED"
    (files / "expected.csv").write_bytes(b"region,total\nB,32\nA,17\n")
    cli(*args, expected=2)
    receipt = files / "fault" / "receipt.json"
    receipt.write_text(receipt.read_text().replace("BLOCK", "PASS"))
    cli("data-result", files / "fault", fault["digest"], expected=2)


@pytest.mark.parametrize(
    "rows,check", [(b"A,15\nA,30\n", "unique"), (b"A,1.5\n", "column"), (b"A,15\nC,30\n", "keys")]
)
def test_wrong_records(files, rows, check):
    (files / "wrong.csv").write_bytes(b"region,total\n" + rows)
    args = ("data-check", files / "export.json", files / "result")
    facts = cli(*args, "--approve", cli(*args)["digest"], expected=1)["facts"]
    if check == "keys":
        diff = facts["difference"]
        assert diff["missing_reference_rows"] == diff["unexpected_output_rows"] == [2]
    else:
        assert any(c["name"] == check and not c["passed"] for c in facts["checks"])


def test_stale_api_approval_and_multiple_sources(files, monkeypatch):
    monkeypatch.setattr(data_check, "run_source", lambda *_: pytest.fail("unexpected request"))
    api = files / "api.json"
    args = ("data-check", api, files / "run")
    proposal = cli(*args)
    raw = json.loads(api.read_bytes())
    raw["api"]["origin"] = "http://127.0.0.1:57321"
    api.write_text(json.dumps(raw))
    cli(*args, "--approve", proposal["digest"], expected=2)
    raw["api"]["origin"] = "https://invalid.example"
    api.write_text(json.dumps(raw))
    cli(*args, expected=2)
    raw["api"]["origin"] = "http://127.0.0.1:57321"
    raw["export"] = "wrong.csv"
    api.write_text(json.dumps(raw))
    cli(*args, expected=2)
    assert not (files / "run").exists()


def test_no_job_when_reference_invalid_or_program_changes(files, monkeypatch):
    monkeypatch.setattr(data_job, "execute", lambda *_: pytest.fail("unexpected execution"))
    args = ("data-check", files / "job.json", files / "run")
    preview = cli(*args)
    (files / "summary.sh").write_bytes(b"exit 1\n")
    cli(*args, "--approve", preview["digest"], expected=2)
    (files / "expected.csv").write_bytes(b"region,total\nA,2\nA,2\n")
    cli(*args, expected=2)
    assert not (files / "run").exists()


def test_incomplete_observer_cannot_pass():
    program, source, output = b"program", b"source", b"output"
    frame = b"job1 0\n3\n" + b"".join(
        data_job.digest(i).encode() + b"\n" for i in (program, source, output)
    )
    job, data = data_job.parse_output(frame + output, program, source)
    assert data == output and job["entries"] == 3
    with pytest.raises(ValueError):
        data_job.parse_output(frame + b"wrong", program, source)
    with pytest.raises(ValueError):
        data_job.parse_output(
            frame.replace(data_job.digest(source).encode(), b"?") + output, program, source
        )
    facts = {
        "job": job | {"cleanup": "UNKNOWN"},
        "output_sha": data_job.digest(data),
        "checks": [{"passed": True}],
        "difference": data_check.compare({(1,): (1,)}, {(1,): (1,)}),
    }
    assert data_check.evaluate(facts) == "INCONCLUSIVE"
    facts["job"]["cleanup"] = "VERIFIED"
    assert data_check.evaluate(facts) == "PASS"
    for mutation in (
        {"entries": 4},
        {"script_unchanged": False},
        {"input_unchanged": False},
        {"exit": 1},
    ):
        assert data_check.evaluate(facts | {"job": facts["job"] | mutation}) == "BLOCK"
    assert data_check.evaluate(facts | {"checks": []}) == "INCONCLUSIVE"
    assert data_check.evaluate(facts | {"job": facts["job"] | {"exit": 124}}) == "INCONCLUSIVE"
