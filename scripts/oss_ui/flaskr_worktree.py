"""Read the pinned tutorial tree and stage untrusted edits as inert data."""

import hashlib
import tarfile

from flaskr_trial import ARCHIVE, VERSION
from pydantic import BaseModel, ConfigDict, Field

FAULTS = {
    "storage": ("flaskr/blog.py", "(title, body, id)", '(title, post["body"], id)'),
    "listing": (
        "flaskr/templates/blog/index.html",
        "{{ post['body'] }}",
        "{{ post['body'][:6] }}",
    ),
}


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(min_length=1, max_length=200)
    old: str = Field(min_length=1, max_length=20000)
    new: str = Field(max_length=20000)


def repository(root, case):
    """No filesystem lookup using a client-provided name. Never expose the harness or records."""
    prefix = f"flask-{VERSION}/examples/tutorial/"
    files = {}
    with (root.parent / "flaskr-source.tar.gz").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE:
            raise ValueError("Unexpected source archive")
        stream.seek(0)
        with tarfile.open(fileobj=stream) as archive:
            for member in archive:
                if member.isfile() and member.name.startswith(prefix):
                    files[member.name[len(prefix) :]] = archive.extractfile(member).read().decode()
    if case != "clean":
        path, old, new = FAULTS[case]
        assert files[path].count(old) == 1
        files[path] = files[path].replace(old, new)
    return files


def revision(files):
    return {
        path.removeprefix("flaskr/"): hashlib.sha256(text.encode()).hexdigest()
        for path, text in files.items()
        if path.startswith("flaskr/")
    }


def staged(files, edits, seen, *, prefix="flaskr/"):
    """Any inspected application file may change. The reference tests stay read-only."""
    if not 1 <= len(edits) <= 16:
        raise ValueError("Out of edit budget")
    result = files.copy()
    for edit in edits:
        if (
            edit.path not in files
            or edit.path not in seen
            or not edit.path.startswith(prefix)
            or result[edit.path].count(edit.old) != 1
            or "\x00" in edit.new
        ):
            raise ValueError("Expected a unique replacement in an inspected source file")
        result[edit.path] = result[edit.path].replace(edit.old, edit.new)
    if result == files:
        raise ValueError("No edits")
    return result


def install(root, before, after, *, prefix="flaskr/"):
    for path, text in after.items():
        if text == before[path]:
            continue
        target = root / path
        if (
            not path.startswith(prefix)
            or target.resolve(strict=True) != target
            or target.stat().st_nlink != 1
            or target.read_bytes() != before[path].encode()
        ):
            raise ValueError("Unexpected change in the disposable application")
        target.write_bytes(text.encode())
