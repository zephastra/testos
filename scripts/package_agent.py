"""Ship the local CLI and stdio dependencies without a development environment."""

import shutil
import subprocess
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def include_agent(root: Path, out: Path, included: tuple[str, ...]) -> None:
    runtime = out / "runtime"
    site = runtime / "Lib" / "site-packages"
    site.mkdir()
    pending = [
        Requirement(x)
        for x in (
            "mcp>=1.28,<2",
            "cryptography>=51.0.1",
            "PyYAML",
            "packaging",
            "psycopg[binary]>=3.2",
            "redis>=6.2,<7",
            "pymysql[rsa]>=1.1.1",
            "grpcio>=1.70,<2",
            "docker>=7.1,<8",
            "pymongo>=4.10,<5",
            "wsproto>=1.2,<2",
        )
    ]
    seen = {canonicalize_name(name) for name in included}
    seen.discard("packaging")
    while pending:
        req = pending.pop()
        name = canonicalize_name(req.name)
        if name in seen:
            continue
        seen.add(name)
        dist = metadata.distribution(name)
        if not req.specifier.contains(dist.version):
            raise RuntimeError(f"Check installed version of {name}")
        for line in dist.requires or ():
            child = Requirement(line)
            if not child.marker or any(
                child.marker.evaluate({"extra": value}) for value in req.extras or {""}
            ):
                pending.append(child)
        if name == "packaging":
            continue
        for part in dist.files or ():
            if (
                part.is_absolute()
                or {"..", "__pycache__", "tests", "test"} & set(part.parts)
                or part.name in {"direct_url.json", "RECORD"}
                # The runtime needs COM support but not the PythonWin IDE or help viewer.
                or (name == "pywin32" and part.parts[0].lower() in {"pythonwin", "pywin32.chm"})
                or part.suffix in {".log", ".dmp", ".db", ".pyc"}
            ):
                continue
            if part.suffix == ".pth" and part.name != "pywin32.pth":
                raise ValueError("Unexpected startup file")
            source = Path(str(dist.locate_file(part)))
            if source.is_symlink() or not source.is_file():
                raise ValueError(f"Unexpected dependency path {part}")
            destination = site / str(part)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    for parent in (
        "apps/cli",
        "drivers/gui",
        "drivers/k6",
        "packages/contracts",
        "packages/kernel",
        "packages/policy",
        "packages/evidence",
        "packages/driver_sdk",
    ):
        directory = root / parent / "src"
        files = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "testos_*/*.py"], cwd=directory
        )
        if not files:
            raise ValueError(f"No tracked modules under {parent}")
        for entry in files.decode().rstrip("\0").split("\0"):
            source = directory / entry
            if source.resolve() != source or source.suffix != ".py":
                raise ValueError("Unexpected source path")
            destination = site / entry
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    shutil.copy2(root / "LICENSE", out)
    shutil.copy2(root / "docs/alpha.md", out / "START-HERE.md")
    for name, args in (
        ("testos", "%*"),
        ("TestOS-Connect", "setup --wizard\npause"),
        ("TestOS-Review", "review-next\npause"),
    ):
        (out / (name + ".cmd")).write_text(
            "@echo off\nsetlocal\nchcp 65001 >nul\n"
            '"%~dp0runtime\\python.exe" -I -B -m testos_cli.main ' + args + "\n",
            encoding="ascii",
        )
    subprocess.run(
        [
            runtime / "python.exe",
            "-I",
            "-B",
            "-c",
            "import mcp.server.stdio, testos_cli.main, testos_cli.connection, "
            "psycopg, pymysql, redis, pymongo, wsproto, docker, grpc",
        ],
        cwd=out,
        check=True,
    )
