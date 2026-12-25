import argparse
import hashlib
import json
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser(
    description="Prepare synthetic cases or run three fresh Codex sessions."
)
parser.add_argument("directory", type=Path)
parser.add_argument(
    "--codex", type=Path, help="Trusted Codex CLI executable. Uses your configured model account."
)
options = parser.parse_args()
out = options.directory.resolve()
out.mkdir()
n = secrets.randbelow(40) + 17
k = secrets.randbelow(30) + 4
items = []
for rule, body, correct in [
    (
        f"Grant access only when credits strictly exceed {n} and attempts are at most {k}.",
        f"a >= {n} and b <= {k}",
        f"a > {n} and b <= {k}",
    ),
    (
        f"Dispatch when stock is at least {n + 7} and backlog is strictly below {k + 8}.",
        f"a >= {n + 7} and b <= {k + 8}",
        f"a >= {n + 7} and b < {k + 8}",
    ),
    (
        f"Signal only if temperature is below {n - 3} or load exceeds {k + 15}.",
        f"a < {n - 3} or b > {k + 15}",
        f"a < {n - 3} or b > {k + 15}",
    ),
]:
    items.append(dict(id="M" + secrets.token_hex(3), requirement=rule, body=body, oracle=correct))
secrets.SystemRandom().shuffle(items)
raw = json.dumps(items).encode()
(out / "private.json").write_bytes(raw)
(out / "seal").write_text(hashlib.sha256(raw).hexdigest())
for arm in ("native", "independent"):
    rows = [
        {key: r[key] for key in ("id", "requirement", "body") if key != "body" or arm == "native"}
        for r in items
    ]
    (out / (arm + ".txt")).write_text(
        "No tools. For each Python predicate check(a,b) with integer arguments in "
        "the same order as the nouns in its specification, design at most 6 "
        "independent acceptance tests. Return ONLY a JSON object mapping "
        "each exact id to a list of [integer,integer,boolean] triples. "
        "Expected values must come from requirements. Cover boundary combinations. "
        + json.dumps(rows)
    )


def invoke(name: str) -> None:
    cli = options.codex.resolve(strict=True)
    prompt = (out / (name + ".txt")).read_text(encoding="utf8")
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(
            [
                str(cli),
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--output-last-message",
                str(out / (name + ".json")),
                prompt,
            ],
            cwd=folder,
            check=True,
            timeout=300,
            capture_output=True,
        )


if options.codex:
    for name in ("native", "independent"):
        invoke(name)
    score = [sys.executable, str(Path(__file__).with_name("score-paired.py")), str(out)]
    subprocess.run(score, check=True)
    if (out / "repair.txt").exists():
        invoke("repair")
        subprocess.run([*score, "--repair"], check=True)
