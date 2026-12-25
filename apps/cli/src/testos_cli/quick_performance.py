"""Local bounded, explicitly approved loopback HTTP measurements."""

import hashlib
import json
import os
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from testos_contracts import ExecutionRequest, PerformanceScenario
from testos_driver_sdk import DriverContext
from testos_k6.plugin import K6Adapter
from testos_kernel.validity import performance_validity
from testos_kernel.verdict import decide

from .engine_store import packages
from .project_scan import Record, fingerprint


def local_path(url: str) -> str:
    if not re.fullmatch(
        r"http://127\.0\.0\.1:[1-9][0-9]{0,4}(?:/[a-zA-Z0-9_-][a-zA-Z0-9_./-]*|/)?", url
    ):
        raise ValueError("Only HTTP on 127.0.0.1 with an explicit port")
    parsed = urlsplit(url)
    path = parsed.path or "/"
    if (
        not parsed.port
        or parsed.port < 1024
        or len(path) > 160
        or "//" in path
        or {".", ".."} & set(path.split("/"))
    ):
        raise ValueError("Invalid loopback port or path")
    return path


def bind_engine(adapter: K6Adapter) -> Record:
    probe = adapter.probe()
    if not probe.available or not probe.fingerprint or not probe.version:
        raise ValueError("k6 unavailable · 请在驱动中心检查 k6")
    executable = shutil.which(adapter.engine.runner.binary)
    if not executable:
        raise ValueError("k6 unavailable")
    binary = Path(executable).resolve(strict=True)
    adapter.configure({"executable_path": str(binary)})

    def engine_sha() -> str:
        with binary.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    return dict(
        driver=adapter.manifest.version,
        version=probe.version,
        engine=probe.fingerprint,
        sha256=engine_sha(),
    )


def dispatch(home: Path, req: Record) -> Record:
    url = req["url"]
    options = req["quick"]
    path = local_path(url)
    if set(options) != {"users", "seconds", "p95", "errors", "contains"}:
        raise ValueError("Invalid measurement")
    for field, low, high in (
        ("users", 1, 5),
        ("seconds", 3, 30),
        ("p95", 1, 60000),
        ("errors", 0, 99),
    ):
        if type(options[field]) is not int or not low <= options[field] <= high:
            raise ValueError("Invalid " + field)
    if not re.fullmatch(r"[\w .-]{1,60}", options["contains"]):
        raise ValueError("Invalid public response marker")
    users = options["users"]
    plan = PerformanceScenario.model_validate(
        dict(
            id="desktop-loopback",
            environment="local",
            target="loopback",
            authorization="desktop-confirmed-scope",
            target_url=url,
            stages=[dict(duration=str(options["seconds"]) + "s", target=users)],
            measurement=dict(min_samples=users * 2),
            driver_options=dict(
                min_workflows=users * 2,
                min_participating_vus=users,
                operations=[dict(id="probe", path=path, contains=options["contains"])],
            ),
            slo=[
                dict(metric="workflow_failed", expression=f"rate<={options['errors'] / 100}"),
                dict(metric="operation_probe", expression=f"p(95)<{options['p95']}"),
            ],
        )
    )
    adapter = K6Adapter()
    info = packages(home / "engines" / "k6", {"engine": "k6", "action": "engine_list"})
    if info.get("active"):
        if not info.get("executable"):
            raise ValueError("k6 checksum mismatch")
        adapter.configure({"executable_path": info["executable"]})
    os.environ["K6_NO_USAGE_REPORT"] = "true"
    for name in list(os.environ):
        if (
            name.lower().endswith("_proxy")
            or name.startswith("K6_")
            and name not in ("K6_NO_USAGE_REPORT", "K6_BIN", "K6_HOME", "K6_CATALOG")
        ):
            del os.environ[name]
    engine = bind_engine(adapter)
    spec = plan.model_dump(mode="json", exclude={"created_at"})
    request = ExecutionRequest(kind="performance", spec=spec)
    adapter.validate(request)
    binding = dict(
        **engine,
        node="desktop-loopback",
        spec=spec,
    )
    digest = fingerprint(binding)
    if req["op"] == "quick_preview":
        return dict(digest=digest, version=engine["version"])
    if req["op"] != "quick_run" or req.get("approved") != digest:
        raise ValueError("Plan or k6 changed. Review again.")

    def authorize(value: str) -> None:
        if value != str(plan.target_url):
            raise PermissionError("Outside approved target")

    rid = uuid4().hex
    directory = home / "quick-performance" / rid
    directory.mkdir(parents=True, exist_ok=False)
    ctx = DriverContext(
        run_id=rid,
        workdir=directory,
        authorize_url=authorize,
        deadline=datetime.now(UTC) + timedelta(seconds=60),
    )
    (directory / "plan.json").write_text(json.dumps(binding), "utf8")
    adapter.prepare(ctx)
    try:
        if bind_engine(adapter) != engine:
            raise ValueError("k6 changed")
        result = adapter.execute(ctx, request)
        obs = result.performance
        if result.error or obs is None:
            raise ValueError("k6 execution failed")
        verdict = decide(obs, plan.slo, performance_validity(plan, obs))
        report = dict(
            id=rid,
            plan=digest,
            validity=verdict.validity.value,
            outcome=verdict.outcome.value,
            release="UNDECIDED",
            reasons=verdict.reasons,
            observations=obs.model_dump(mode="json"),
        )
        (directory / "report.json").write_text(json.dumps(report), "utf8")
        return {**report, "sha": fingerprint(report)}
    finally:
        adapter.cleanup(ctx)
