"""Prepare randomized assignments. No client is launched and no outcomes are inferred."""

import hashlib
import itertools
import json
import random
import sys
from pathlib import Path


def prepare(folder: Path, seed: int) -> None:
    folder.mkdir(parents=True, exist_ok=False)
    rng = random.Random(seed)
    trials = []
    for phase in ("cold", "history"):
        batch = []
        for client, project, repeat in itertools.product(
            ("codex", "workbuddy"), ("refund", "booking"), range(3)
        ):
            pair = f"{phase}-{client}-{project}-{repeat}"
            run_seed = rng.randrange(2**31)
            for mode in ("native", "skill", "testos"):
                blind = hashlib.sha256(f"{seed}:{pair}:{mode}".encode()).hexdigest()[:20]
                batch.append(
                    {
                        "id": blind,
                        "pair": pair,
                        "client": client,
                        "project": project,
                        "phase": phase,
                        "arm": mode,
                        "seed": run_seed,
                        "status": "NOT_RUN",
                        "model": None,
                        "snapshot": None,
                        "duration_s": None,
                        "cost": None,
                        "tokens": None,
                    }
                )
        rng.shuffle(batch)
        trials.extend(batch)
    (folder / "private-assignments.json").write_text(
        json.dumps({"seed": seed, "trials": trials}, indent=2), encoding="utf8"
    )
    blinded = [
        {"id": row["id"], "evidence": None, "confirmed": None, "rejected": None} for row in trials
    ]
    rng.shuffle(blinded)
    (folder / "review-template.json").write_text(json.dumps(blinded, indent=2), encoding="utf8")
    print(len(trials), "NOT_RUN")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), int(sys.argv[2]))
