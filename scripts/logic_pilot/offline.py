"""Re-score the published synthetic data, never invoke a client or access an account."""

import argparse
import os
from pathlib import Path

from corpus import PROTOCOL, SKILL, TASKS
from measure import prepare, score
from session import digest, read, write


def main(out):
    saved = read(Path(__file__).with_name("synthetic.json"))
    if saved["protocol"]["seal"] != digest([TASKS, PROTOCOL, SKILL]):
        raise ValueError("Trial protocol has changed")
    out.mkdir(parents=True, exist_ok=False)
    write(out / "protocol.json", saved["protocol"])
    # Original receipts and times are provenance only, never a new model run.
    for i, result in enumerate(saved["receipts"], 1):
        folder = out / f"invocation-{i}"
        folder.mkdir()
        write(folder / "result.json", result)
    for arm in ("developer", *PROTOCOL["arms"]):
        write(out / f"{arm}.json", saved["responses"][arm])
    os.environ["TESTOS_PROJECT_HOME"] = str(out / "mutations")
    write(out / "replay-info.json", {"mode": "offline", "fixture": digest(saved)})
    prepare(out)
    score(out)
    summary = read(out / "summary.json")
    for arm, r in summary["arms"].items():
        if digest({k: v for k, v in r.items() if k != "seconds"}) != saved["expected"][arm]:
            raise RuntimeError("Reproduction differs: " + arm)
    print("Reproduced all four sets of results offline.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fresh_directory", type=Path)
    main(parser.parse_args().fresh_directory.resolve())
