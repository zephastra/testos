"""Compare our locally built Windows installer payload to its companion portable ZIP."""

import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOTS = {
    "resources",
    "runtime",
    "modules",
    "TestOS.exe",
    "testos.cmd",
    "TestOS-Review.cmd",
    "TestOS-Connect.cmd",
    "version.txt",
    "START-HERE.md",
    "LICENSE",
}


def inventory(artifact: Path) -> dict[str, str]:
    # The .NET builder embeds an unmodified, comment-free ZIP resource.
    with artifact.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    payload: Path | io.BytesIO = artifact
    if artifact.suffix.lower() == ".exe":
        raw = artifact.read_bytes()
        end = raw.rindex(b"PK\x05\x06") + 22
        payload = io.BytesIO(raw[:end])
    with ZipFile(payload) as archive:
        files = {}
        sizes: Counter[str] = Counter()
        for item in archive.infolist():
            name = item.filename.replace("\\", "/")
            top = name.split("/")[0]
            key = name.casefold()
            if (
                key in files
                or top not in ROOTS
                or ".." in name.split("/")
                or {"example", "project-example", "mutation-example"}.intersection(
                    key.split("/")[:-1]
                )
                or key.endswith(("desk_samples.py", "pywin32.chm"))
                or "/site-packages/pythonwin/" in key
            ):
                raise ValueError("Unexpected distribution entry: " + name)
            with archive.open(item) as source:
                files[key] = hashlib.file_digest(source, "sha256").hexdigest()
            sizes["browser" if name.startswith("modules/browsers/") else top] += item.compress_size
        if set(sizes) != ROOTS | {"browser"}:
            raise ValueError("Incomplete distribution")
        print(
            json.dumps(
                dict(
                    file=artifact.name,
                    sha256=sha,
                    bytes=artifact.stat().st_size,
                    entries=len(files),
                    compressed=sizes,
                )
            )
        )
        return files


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Pass the local setup EXE and its portable ZIP")
    if inventory(Path(sys.argv[1])) != inventory(Path(sys.argv[2])):
        raise SystemExit("Different installation payloads")
