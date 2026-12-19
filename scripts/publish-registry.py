"""Deploy the verified GitHub artifact via existing SSH. Run at the repository root."""

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

REPO = "zephastra/testos"
SITE = "https://testos.zephastra.com/registry/"


def output(*args: str) -> str:
    return subprocess.check_output(args, encoding="utf-8").strip()


def inventory(folder: Path) -> dict[str, str]:
    return {
        f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in folder.rglob("*")
        if f.is_file()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Existing TestOS deployment SSH user@host")
    parser.add_argument("--identity", required=True)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    sha = output("git", "rev-parse", "--verify", args.revision + "^{commit}")
    for _ in range(60):
        runs = json.loads(output("gh", "api", f"repos/{REPO}/actions/runs?head_sha={sha}"))
        run = next(
            (
                r
                for r in runs["workflow_runs"]
                if r["path"] == ".github/workflows/registry.yml"
                and r["head_branch"] in {"main", "dev/next"}
                and r["event"] == "push"
            ),
            None,
        )
        if run and run["status"] == "completed":
            break
        time.sleep(5)
    else:
        raise RuntimeError("Timed out waiting for signed catalog CI")
    if not run or run["conclusion"] != "success":
        raise RuntimeError("Catalog CI failed")
    print("CI", run["html_url"], flush=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        folder = root / "artifact"
        local = root / "local"
        subprocess.run(
            ["node", "scripts/registry.mjs", "build", "registry", str(local)], check=True
        )
        subprocess.run(
            [
                "gh",
                "run",
                "download",
                str(run["id"]),
                "-R",
                REPO,
                "-n",
                "testos-registry",
                "-D",
                str(folder),
            ],
            check=True,
        )
        files = inventory(local)
        if inventory(folder) != files or any(p.is_symlink() for p in folder.rglob("*")):
            raise RuntimeError("CI artifact differs from local signed release")
        index = json.loads((local / "index.json").read_bytes())
        seq = int(index["sequence"])
        print("Matched", len(files), "files, release", seq, flush=True)
        if args.check_only:
            return
        archive = root / "catalog.tar.gz"
        with tarfile.open(archive, "w:gz") as stream:
            for name in files:
                stream.add(folder / name, arcname=name)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        target = args.target
        if target.startswith("-"):
            raise ValueError("Invalid host")
        options = [
            "-i",
            os.path.expanduser(args.identity),
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=12",
        ]
        ssh = ["ssh", *options, target]
        base = "cd ~/deploy/nginx/conf.d/testos-registry"
        activate = f"""set -eu
{base}
exec 9>.publish.lock
flock -n 9
old=$(readlink current)
case "$old" in v[0-9]*) ;; *) exit 17;; esac
current=$(python3 -c 'import json; print(json.load(open("current/index.json"))["sequence"])')
test "$current" -le {seq}
dir=$(mktemp -d release.XXXXXXXX)
cat > "$dir/archive"
echo '{digest}  '"$dir/archive" | sha256sum -c - >/dev/null
mkdir "$dir/files"
tar -xzf "$dir/archive" -C "$dir/files"
chmod -R a+rX "$dir/files"
if test -d v{seq};then
  diff -qr "$dir/files" v{seq} >/dev/null
else
  mv "$dir/files" v{seq}
fi
ln -s v{seq} "$dir/link"
mv -Tf "$dir/link" current
echo "$old"
"""
        with archive.open("rb") as data:
            old = subprocess.check_output([*ssh, activate], stdin=data, text=True).strip()
        try:
            for path, expected in files.items():
                with urlopen(SITE + path, timeout=20) as resp:
                    if (
                        resp.url != SITE + path
                        or hashlib.sha256(resp.read(2**20)).hexdigest() != expected
                    ):
                        raise RuntimeError("Public file mismatch " + path)
        except BaseException:
            rollback = f"""set -eu
{base}
exec 9>.publish.lock
flock -n 9
test "$(readlink current)" = v{seq}
ln -s {shlex.quote(old)} rollback.$$
mv -Tf rollback.$$ current
"""
            subprocess.run([*ssh, rollback], check=True)
            raise
        print("HTTPS verified", SITE, seq)


if __name__ == "__main__":
    main()
