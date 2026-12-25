"""Bundle the installed Windows CPython runtime for local offline testing."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

from package_agent import include_agent
from testos_cli.desktop_update import VERSION
from testos_cli.model_lab import fixture, implementation

root = Path(__file__).resolve().parents[1]
base = Path(sys.base_prefix)
out = root / "work" / ("TestOS-Local-" + str(time.time_ns()))
out.mkdir(parents=True)
desktop_root = root / "apps/desktop"
for metadata_file in ("package.json", "src-tauri/tauri.conf.json"):
    if json.loads((desktop_root / metadata_file).read_text("utf-8"))["version"] != VERSION:
        raise ValueError("Desktop version mismatch")
(out / "version.txt").write_text(VERSION, encoding="ascii")
runtime = out / "runtime"
runtime.mkdir()
for name in ("python.exe", "LICENSE.txt"):
    shutil.copy2(base / name, runtime)
for lib in base.glob("*.dll"):
    shutil.copy2(lib, runtime)
for folder in ("Lib", "DLLs"):
    shutil.copytree(
        base / folder,
        runtime / folder,
        ignore=shutil.ignore_patterns(
            "site-packages",
            "__pycache__",
            "*.pyc",
            "test",
            "tests",
            "ensurepip",
            "idlelib",
            "tkinter",
            "_tkinter.pyd",
            "tcl*.dll",
            "tk*.dll",
        ),
    )
# Include the local pytest runtime and distribution license files for offline replay.
included = (
    "pillow", "httpx", "httpcore", "h11", "anyio", "idna", "certifi",
    "typer", "click", "shellingham", "annotated-doc", "rich", "markdown-it-py", "mdurl",
    "psutil",
    "playwright",
    "greenlet",
    "typing_extensions",
    "pydantic",
    "pydantic_core",
    "typing_inspection",
    "annotated_types",
    "pytest",
    "pluggy",
    "packaging",
    "iniconfig",
    "colorama",
    "pygments",
)
for dependency in included:
    dist = metadata.distribution(dependency)
    for part in dist.files or []:
        if (".." in part.parts or part.is_absolute() or "__pycache__" in part.parts
                or part.name in {"direct_url.json", "RECORD"}):
            continue
        target = runtime / "Lib" / str(part)
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(Path(str(dist.locate_file(part))), target)
# Ship the matching local browser without copying the machine's browser cache.
node_binary = runtime / "Lib/playwright/driver/node.exe"
node_version = (
    subprocess.check_output([node_binary, "--version"], text=True).strip().removeprefix("v")
)
with node_binary.open("rb") as stream:
    node_pin = hashlib.file_digest(stream, "sha256").hexdigest()
(out / "node-catalog.json").write_text(json.dumps({node_version: node_pin}))
browser_spec = json.loads((runtime / "Lib/playwright/driver/package/browsers.json").read_text())
rev = next(
    b["revision"] for b in browser_spec["browsers"] if b["name"] == "chromium-headless-shell"
)
shell = "chromium_headless_shell-" + rev
browser_root = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH", root / "work/browsers"))
# A previously used headless shell can write logs next to its executable.
shutil.copytree(
    browser_root / shell,
    out / "modules" / "browsers" / shell,
    ignore=shutil.ignore_patterns("*.log", "*.dmp"),
)
for origin, package, tool in [
    ("apps/cli", "testos_cli", "guided"),
    ("apps/cli", "testos_cli", "ui_client"),
    ("apps/cli", "testos_cli", "agent_hook"),
    ("apps/cli", "testos_cli", "local_check"),
    ("apps/cli", "testos_cli", "studio"),
    ("apps/cli", "testos_cli", "engine_store"),
    ("apps/cli", "testos_cli", "flow_worker"),
    ("packages/kernel", "testos_kernel", "form"),
    ("packages/kernel", "testos_kernel", "browser_case"),
    ("drivers/gui", "testos_gui", "browser_case"),
    ("drivers/gui", "testos_gui", "site_forms"),
    ("apps/cli", "testos_cli", "browser_site"),
    ("apps/cli", "testos_cli", "browser_binding"),
    ("apps/cli", "testos_cli", "browser_setup"),
    ("packages/kernel", "testos_kernel", "assistant"),
    ("packages/kernel", "testos_kernel", "strength"),
    ("apps/cli", "testos_cli", "ui_report"),
    ("apps/cli", "testos_cli", "ui_vision"),
    ("drivers/gui", "testos_gui", "surface"),
    ("drivers/gui", "testos_gui", "tour"),
    ("drivers/gui", "testos_gui", "exercises"),
    ("drivers/gui", "testos_gui", "observations"),
    ("drivers/gui", "testos_gui", "inspection"),
    ("drivers/gui", "testos_gui", "affordance"),
    ("drivers/gui", "testos_gui", "menu_probe"),
    ("drivers/gui", "testos_gui", "view_context"),
    ("drivers/gui", "testos_gui", "captions"),
    ("drivers/gui", "testos_gui", "dependencies"),
    ("drivers/gui", "testos_gui", "native_cases"),
    ("packages/kernel", "testos_kernel", "ui_map"),
    ("packages/kernel", "testos_kernel", "ui_explore"),
    ("packages/kernel", "testos_kernel", "ui_review"),
    ("packages/kernel", "testos_kernel", "machines"),
    ("packages/kernel", "testos_kernel", "mutation"),
    ("packages/kernel", "testos_kernel", "example_logic"),
    ("apps/cli", "testos_cli", "review_methods"),
    ("apps/cli", "testos_cli", "static_review"),
    ("apps/cli", "testos_cli", "model_lab"),
    ("apps/cli", "testos_cli", "project_scan"),
    ("apps/cli", "testos_cli", "scan_session"),
    ("apps/cli", "testos_cli", "static_hints"),
    *(("apps/cli", "testos_cli", name) for name in (
        "professional", "local_plan", "local_verification", "local_consistency",
        "local_observer", "local_fixture", "local_load", "local_series", "local_soak",
        "load_history", "local_api", "local_retest", "ui_tour", "ui_map",
        "form_check", "form_workflow", "form_suggest", "form_adapter", "form_planner",
        "form_generate", "browser_case", "browser_choice", "browser_directed", "browser_workflow",
    )),
    *(("drivers/gui", "testos_gui", name) for name in (
        "form", "form_scan", "session", "dynamic", "plugin", "web", "actions", "base", "verifiers",
    )),
    ("apps/cli", "testos_cli", "quick_performance"),
    ("packages/kernel", "testos_kernel", "validity"),
    ("packages/kernel", "testos_kernel", "verdict"),
    ("apps/cli", "testos_cli", "project_center"),
    ("apps/cli", "testos_cli", "project_suite"),
    ("apps/cli", "testos_cli", "native_project"),
    ("apps/cli", "testos_cli", "observations"),
    ("apps/cli", "testos_cli", "desk_ai"),
    ("apps/cli", "testos_cli", "watch_repair"),
    ("apps/cli", "testos_cli", "project_insights"),
    ("apps/cli", "testos_cli", "project_impact"),
    ("apps/cli", "testos_cli", "runtime_review"),
    ("apps/cli", "testos_cli", "project_checks"),
    ("apps/cli", "testos_cli", "api_inventory"),
    ("apps/cli", "testos_cli", "project_engine"),
    ("apps/cli", "testos_cli", "project_history"),
    ("apps/cli", "testos_cli", "example_runner"),
    ("apps/cli", "testos_cli", "sequence_pairs"),
    ("apps/cli", "testos_cli", "relation_runner"),
]:
    dest = out / "modules" / package
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "__init__.py").touch()
    shutil.copy2(root / origin / "src" / package / (tool + ".py"), dest)
shutil.copytree(root/"drivers/k6/src/testos_k6",out/"modules/testos_k6",
                ignore=shutil.ignore_patterns("__pycache__"))
for package in ("contracts", "policy", "driver_sdk", "evidence"):
    shutil.copytree(root / "packages" / package / "src" / ("testos_" + package),
        out / "modules" / ("testos_" + package), ignore=shutil.ignore_patterns("__pycache__"))
# Expose only the adapter helper to isolated form subprocesses.
helper = runtime / "Lib" / "testos_cli"
helper.mkdir()
shutil.copy2(out / "modules/testos_cli/form_adapter.py", helper)
desktop = root / "apps/desktop"
include_agent(root, out, included)
if os.environ.get("TESTOS_TEAM_UI") == "1":
    raise ValueError("Personal Alpha must be built with team UI disabled")
tauri = desktop / "src-tauri"
subprocess.run(["node", "build.cjs"], cwd=desktop, check=True, stdout=sys.stderr)
build_env = os.environ.copy()
flags = build_env.get("CARGO_ENCODED_RUSTFLAGS", "").split("\x1f")
flags.extend([f"--remap-path-prefix={Path.home()}=/builder", f"--remap-path-prefix={root}=/src"])
build_env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(filter(None, flags))
subprocess.run(
    ["cargo", "build", "--release", "--locked", "--quiet", "-j", "6"],
    cwd=tauri,
    env=build_env,
    check=True,
    stdout=sys.stderr,
)
shutil.copy2(tauri / "target/release/TestOS.exe", out)
shutil.copy2(desktop / "bridge.py", out)
shutil.copy2(desktop / "portable_agent_hook.py", out / "testos_cli.agent_hook.py")
shutil.copy2(desktop / "cloud.py", out)
shutil.copy2(desktop / "local_models.py", out)

sample = out / "example"
sample.mkdir()
rule, variants, _ = fixture("refund")
for name, data in {
    "rule": rule,
    "candidate": variants["late_dispatch"],
    "control": implementation("refund"),
}.items():
    (sample / (name + ".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
probe = out / "mutation-example"
probe.mkdir()
(probe / "README.md").write_text(
    "A reading must exceed threshold 10 to trigger.\n", encoding="utf8"
)
(probe / "sensor.py").write_text("def trigger(value):\n    return value > 10\n", encoding="utf8")
(probe / "test_sensor.py").write_text(
    "from sensor import trigger\n\ndef test_range():\n    assert trigger(11)\n"
    "    assert not trigger(9)\n",
    encoding="utf8",
)
trial = out / "project-example"
trial.mkdir()
for filename, body in {
    "README.md": (
        "A paid order must reserve stock only once, even after a retry with a new event ID.\n"
    ),
    "inventory.py": """def reserve(stock, seen, order, event):
    if event not in seen:
        seen.add(event)
        return stock - 1
    return stock
""",
    "ledger.py": """import sqlite3

def reconcile(stock):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create table stock (quantity integer)")
        db.execute("insert into stock values (?)", (stock,))
        return db.execute("select quantity from stock").fetchone()[0]
    finally:
        db.close()
""",
    "orders.py": """from inventory import reserve
from ledger import reconcile

def remaining(messages):
    stock, seen = 10, set()
    for order, event in messages:
        stock = reserve(stock, seen, order, event)
    return reconcile(stock)
""",
    "test_normal.py": """from orders import remaining

def test_two_orders():
    assert remaining([('A','e1'),('B','e2')]) == 8
""",
    "test_retry.py": """from orders import remaining

def test_delivery_retry():
    assert remaining([('A','e1'),('B','e2'),('A','e3')]) == 8
""",
}.items():
    (trial / filename).write_text(body, encoding="utf8")
# Fail packaging if a lazy bridge import is missing from the portable module set.
subprocess.run(
    [
        runtime / "python.exe", "-I", "-B", "-S", "-c",
        "import sys;sys.path.insert(0,sys.argv[1]);"
        "from testos_cli import professional, form_planner, form_workflow, form_suggest, ui_map;"
        "from testos_cli import browser_workflow, browser_setup;"
        "from testos_cli.form_generate import review, samples",
        str(out / "modules"),
    ],
    check=True,
)
print(out)
