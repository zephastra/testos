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


@pytest.mark.parametrize(
    "paths",
    [
        ["../bad"],
        ["/root"],
        ["file.txt:sub"],
        ["dir//x"],
        ["a\\b"],
        ["a", "A"],
        ["x", "x/a"],
        ["a/$b"],
        ["a/COM1.js"],
        ["link/./abc"],
        ["a/xx."],
        ["a/ hello"],
    ],
)
def test_bundle_rejects_unsafe_names(paths):
    with pytest.raises(ValueError):
        data_job.Job(script="run.sh", input="input.csv", image="a" * 64, sources=paths)


def test_source_observation_binds_paths_and_contents():
    files = {"lib/task.js": b"source", "main.js": b"call()"}
    expected = data_job.digest(
        "".join(f"{data_job.digest(v)}  app/{k}\n" for k, v in files.items()).encode()
    )
    frame = f"job1 0\n7\n{expected}\n".encode() + b"body"
    facts, payload = data_job.source_facts(frame, files)
    assert (
        facts == {"sources_unchanged": True, "expected_entries": 7}
        and payload == b"job1 0\n7\nbody"
    )
    wrong, _ = data_job.source_facts(frame, dict(files, other=b"unexpected"))
    assert not wrong["sources_unchanged"]
    base = {
        "cleanup": "VERIFIED",
        "exit": 0,
        "entries": 7,
        "input_unchanged": True,
        "output_present": True,
        "script_unchanged": True,
    }
    assert data_check.evaluate({"job": base | facts | {"sources_unchanged": False}}) == "BLOCK"
    assert data_check.evaluate({"job": base | facts | {"entries": 8}}) == "BLOCK"


def test_review_and_retest_are_separate(files, monkeypatch):
    from testos_cli.data_agent import packet

    plan = files / "job.json"
    config = json.loads(plan.read_bytes())
    config["job"]["sources"] = ["main.js", "unused.js"]
    plan.write_text(json.dumps(config))
    src = files / "app"
    src.mkdir()
    (src / "main.js").write_bytes(b"fix me")
    (src / "unused.js").write_bytes(b"private-marker")
    runs = []

    def execute(job, program, sample, bundle):
        runs.append(bundle)
        return dict(
            exit=0,
            entries=6,
            expected_entries=6,
            cleanup="VERIFIED",
            input_unchanged=True,
            output_present=True,
            script_unchanged=True,
            sources_unchanged=True,
        ), (files / "wrong.csv").read_bytes()

    monkeypatch.setattr(data_job, "execute", execute)
    stage = files / "failure"
    args = ["data-check", plan, stage]
    preview = cli(*args)
    (src / "unused.js").write_bytes(b"private-marker-modified")
    cli(*args, "--approve", preview["digest"], expected=2)
    assert not runs
    pin = cli(*args, "--approve", cli(*args)["digest"], expected=1)["digest"]
    assert len(runs) == 1
    with pytest.raises(ValueError):
        packet(files, stage, pin, ["../job.json"])
    share = ["data-agent", files, stage, pin, files / "session", "--share", "main.js"]
    public = cli(*share)
    assert public["sources"] == {"main.js": "fix me"} and "private-marker" not in json.dumps(public)
    assert str(files) not in json.dumps(public)
    cli(*share, "--offer", "0" * 64, expected=2)
    clients = files / "clients"
    cli(*share, "--clients", clients, expected=2)
    assert not clients.exists()
    conf = cli(*share, "--offer", public["offer"], "--clients", clients)
    assert conf["executed"] is False
    for config_file in ("codex.toml", "workbuddy.json", "openclaw.json"):
        text = (clients / config_file).read_text(encoding="utf8")
        assert "data-agent" in text and "main.js" in text and "unused.js" not in text
    assert not (files / "session").exists()
    (files / "session").mkdir()
    draft = dict(offer=public["offer"], edits=[dict(source="main.js", old="fix me", new="fixed")])
    (files / "session" / "proposal.json").write_text(json.dumps(draft))
    cli(*share, "--patch", "0" * 64, expected=2)
    assert cli(*share, "--patch", data_check.fingerprint(draft))["executed"] is False
    patch = (files / "session" / "candidate.patch").read_bytes()
    assert b"+fixed" in patch and b"No newline" in patch and b"private-marker" not in patch
    assert (src / "main.js").read_bytes() == b"fix me"
    cli(*share, "--patch", data_check.fingerprint(draft), expected=2)
    (src / "main.js").write_bytes(b"fixed")
    cli(*share, expected=2)
    retry = ["data-check", plan, files / "retry", "--previous", stage, "--previous-sha", pin]
    assert cli(*retry)["parent"] == pin
    (files / "summary.sh").write_bytes(b"exit 0\n")
    cli(*retry, expected=2)
    assert len(runs) == 1


def test_exact_proposal_is_inert_and_has_no_unshared_paths():
    from testos_cli.data_agent import edited

    src = {"entry.js": "one two three two"}
    a = dict(source="entry.js", old="one", new="first")
    b = dict(a, old="three", new="third")
    assert edited(src, [a, b]) == {"entry.js": "first two third two"}
    assert src["entry.js"] == "one two three two"
    for edits in (
        [],
        [a, a],
        [dict(a, old="two")],
        [dict(a, source="../entry.js")],
        [dict(a, new="one")],
        [dict(a, old="one two"), a],
        [dict(a, run="yes")],
    ):
        with pytest.raises(ValueError):
            edited(src, edits)
