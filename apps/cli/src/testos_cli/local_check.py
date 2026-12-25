"""Read-only first run. Never import a target module or infer permission to run scripts."""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

if TYPE_CHECKING:
    import typer

MARKERS = {
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "package.json": "Node.js",
    "go.mod": "Go",
    "Cargo.toml": "Rust",
    "pom.xml": "Java",
    "build.gradle": "JVM",
}
SKIP = {
    ".git",
    ".venv",
    "node_modules",
    "artifacts",
    "reports",
    "testos-results",
    ".next",
    "dist",
    "build",
    "__pycache__",
}


def git(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *args],
        check=True,
        # Git must not inherit the MCP server's active protocol pipe on Windows.
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=20,
    ).stdout


def repository(folder: Path) -> Path:
    try:
        return Path(git(folder, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        try:
            import typer
        except ImportError:
            raise ValueError("Choose a local Git working tree.") from exc
        raise typer.BadParameter("Choose a local Git working tree.") from exc


def discover(root: Path) -> dict[str, Any]:
    paths = (
        git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        .decode()
        .split("\0")
    )
    files = [Path(s) for s in paths if s and not SKIP.intersection(Path(s).parts)]
    modules = {p.as_posix(): MARKERS[p.name] for p in files if p.name in MARKERS}
    tools = set()
    for path in files:
        if path.name.startswith("test_") and path.suffix == ".py" or path.name == "pytest.ini":
            tools.add("pytest")
        if path.name.startswith("playwright.config."):
            tools.add("Playwright")
        if path.name.startswith("vitest.config."):
            tools.add("Vitest")
        if path.name.startswith("jest.config."):
            tools.add("Jest")
    return {
        "project": root.name,
        "modules": modules,
        "detected": sorted(tools),
        "scope": "read-only discovery",
        "next": "testos check",
    }


def inspect_changes(root: Path, base: str | None = None) -> dict[str, Any]:
    try:
        revision = (
            git(root, "rev-parse", "--verify", "--end-of-options", (base or "HEAD") + "^{commit}")
            .decode()
            .strip()
        )
    except subprocess.CalledProcessError:
        if base or git(root, "rev-list", "--all", "--max-count=1").strip():
            raise ValueError("Unknown base commit") from None
        revision = ""
    raw = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    raw += (
        git(
            root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--name-only",
            "-z",
            revision,
        )
        if revision
        else git(root, "ls-files", "-z")
    )
    snapshot = hashlib.sha256(revision.encode())
    checks = []
    for name in sorted(set(raw.decode().split("\0")) - {""}):
        path = root / name
        if SKIP.intersection(Path(name).parts) or name.startswith(".workbuddy/memory/"):
            continue
        snapshot.update(name.encode() + b"\0")
        state = "UNSUPPORTED"
        detail = ""
        if any(
            part.lower().startswith(".env") or part.lower().endswith((".key", ".pem", ".p12"))
            for part in Path(name).parts
        ):
            state = "EXCLUDED"
        elif path.is_symlink() or not path.resolve().is_relative_to(root) or path.resolve() != path:
            state = "LINK"
        elif not path.exists():
            state = "DELETED"
        elif path.is_file() and path.stat().st_size <= 2_000_000:
            data = path.read_bytes()
            snapshot.update(hashlib.sha256(data).digest())
            try:
                if path.suffix in {".py", ".pyi"}:
                    compile(data, name, "exec", dont_inherit=True)
                    state = "VALID_SYNTAX"
                elif path.suffix == ".json":
                    json.loads(data)
                    state = "VALID_SYNTAX"
            except (SyntaxError, ValueError, RecursionError) as exc:
                state = "INVALID_SYNTAX"
                detail = f"{type(exc).__name__} line {getattr(exc, 'lineno', '?')}"
        else:
            state = "NOT_READ"
        snapshot.update(state.encode())
        checks.append({"file": name, "status": state, "detail": detail})
    states = {c["status"] for c in checks}
    status = (
        "ERROR"
        if "INVALID_SYNTAX" in states
        else "CLEAN"
        if not checks
        else "OK"
        if states == {"VALID_SYNTAX"}
        else "PARTIAL"
    )
    return {
        "project": root.name,
        "base": revision or None,
        "snapshot": snapshot.hexdigest(),
        "status": status,
        "checks": checks,
        "scope": "Python/JSON syntax only",
        "business_acceptance": "NOT_ASSESSED",
    }


def run_tests(root: Path, suite: str) -> int:
    commands = {
        "pytest": [sys.executable, "-m", "pytest", "-q"],
        "npm": ["npm.cmd" if os.name == "nt" else "npm", "test"],
    }
    if suite not in commands:
        import typer

        raise typer.BadParameter("Supported suites: pytest or npm")
    try:
        code = subprocess.run(commands[suite], cwd=root, timeout=600).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 2
    return 0 if code == 0 else 1 if code == 1 else 2


def register(app: "typer.Typer") -> None:
    import typer

    @app.command("init")
    def initialize(folder: Annotated[Path, typer.Argument()] = Path(".")) -> None:
        """Detect the Git project's languages and test tools without modifying it."""
        typer.echo(json.dumps(discover(repository(folder)), ensure_ascii=False, indent=2))

    @app.command("check")
    def check(
        folder: Annotated[Path, typer.Argument()] = Path("."), base: str | None = None
    ) -> None:
        """Check changed Python and JSON syntax. Exit 2 for incomplete coverage."""
        try:
            report = inspect_changes(repository(folder), base)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise typer.BadParameter("Unable to read changes or base revision") from exc
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2))
        raise typer.Exit({"OK": 0, "CLEAN": 0, "ERROR": 1, "PARTIAL": 2}[report["status"]])

    @app.command("watch")
    def watch(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        interval: Annotated[int, typer.Option(min=1, max=3600)] = 3,
        suite: str = "pytest",
        allow_project_tests: bool = False,
    ) -> None:
        """Check stable changes. Only run tests with explicit opt-in. Ctrl+C stops."""
        root = repository(folder)
        previous = emitted = ""
        while True:
            result = inspect_changes(root)
            current = result["snapshot"]
            if previous == current and current != emitted:
                if allow_project_tests and result["status"] in {"PARTIAL", "OK"}:
                    result["suite_exit"] = run_tests(root, suite)
                    after = inspect_changes(root)["snapshot"]
                    result["changed_during_run"] = current != after
                    if current != after:
                        typer.echo(json.dumps(result, ensure_ascii=False))
                        raise typer.Exit(2)
                typer.echo(json.dumps(result, ensure_ascii=False))
                emitted = current
            previous = current
            time.sleep(interval)

    @app.command("verify")
    def verify(
        folder: Annotated[Path, typer.Argument()] = Path("."),
        suite: str = typer.Option("pytest"),
        allow_project_tests: bool = False,
    ) -> None:
        """Run a trusted project's selected test suite with local user privileges."""
        root = repository(folder)
        if not allow_project_tests:
            raise typer.BadParameter(
                "Review the project before using --allow-project-tests in isolation."
            )
        before = inspect_changes(root)
        if before["status"] == "ERROR":
            typer.echo(json.dumps(before, ensure_ascii=False))
            raise typer.Exit(1)
        code = run_tests(root, suite)
        changed = inspect_changes(root)["snapshot"] != before["snapshot"]
        typer.echo(
            json.dumps(
                {
                    "suite": suite,
                    "snapshot": before["snapshot"],
                    "suite_exit": code,
                    "changed_during_run": changed,
                    "business_acceptance": "NOT_ASSESSED",
                }
            )
        )
        raise typer.Exit(2 if changed else code)
