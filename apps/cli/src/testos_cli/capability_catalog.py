"""The only composition root for trusted agent capabilities."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from testos_driver_sdk.capabilities import Capability, CapabilityRegistry


@lru_cache(maxsize=1)
def registry() -> CapabilityRegistry:
    from . import (
        async_method,
        async_observation,
        concurrent_method,
        consistency_method,
        file_checks,
        mysql_reader,
        postgres_reader,
        queue_method,
        redis_reader,
    )

    def bound(root: Path, engine: str) -> bool:
        from . import flow_observer

        try:
            return (
                flow_observer.registered(root) and flow_observer.configured(root).engine == engine
            )
        except (ValueError, OSError, KeyError, TypeError, RecursionError):
            return False

    drivers = file_checks.catalog(b"")
    legacy: dict[str, str | None] = {
        "project": "project",
        "api": "api",
        "managed_api_flow": "flow",
        "browser_discovery": "discover",
        "reversible_checks": "interact",
        "ui": "ui",
        "form": "form",
        "verification": "verification",
        "load": "load",
        "series": "soak",
        "files": "state",
        "sqlite": "state",
        "postgresql_projection": None,
        "mysql_projection": None,
        "latency_trace": None,
        "queue_trace": None,
        "sequence_trace": None,
        "process_trace": None,
        "overlap": "state",
        "repeated_state": "state",
        "response_records": None,
    }
    aliases = {"json-records": "json", "csv-export": "csv"}
    return CapabilityRegistry(
        Capability(
            "redis_observer",
            "observer",
            "1",
            None,
            lambda: redis_reader.connect,
            "redis",
            lambda root: (
                async_observation.present(root, "eventual")
                or async_observation.present(root, "queue")
            ),
        ),
        Capability(
            "async_poll",
            "method",
            "1",
            "eventual",
            lambda: async_method.poll,
            "redis",
            lambda root: async_observation.present(root, "eventual"),
        ),
        Capability(
            "queue_delivery",
            "method",
            "1",
            "queue",
            lambda: queue_method.Queue,
            "redis",
            lambda root: async_observation.present(root, "queue"),
        ),
        *(Capability(k, "method", "1", v) for k, v in legacy.items()),
        *(
            Capability(aliases.get(d, d), "driver", drivers.manifest(d).version, "data")
            for d in drivers.list()
        ),
        Capability(
            "postgresql_live_projection",
            "observer",
            "1",
            "sequence",
            lambda: postgres_reader,
            "psycopg",
            lambda root: bound(root, "postgresql"),
        ),
        Capability(
            "mysql_live_projection",
            "observer",
            "1",
            "sequence",
            lambda: mysql_reader,
            "pymysql",
            lambda root: bound(root, "mysql"),
        ),
        Capability(
            "concurrent_api_sequence", "method", "1", "sequence", lambda: concurrent_method.attempt
        ),
        Capability(
            "row_consistency", "method", "1", "sequence", lambda: consistency_method.compare
        ),
    )


def describe(root: Path) -> list[dict[str, Any]]:
    return [
        dict(
            id=item.id,
            kind=item.kind,
            version=item.version,
            objective=item.objective,
            dependency_present=item.installed if item.factory else None,
            configured=item.configured(root) if item.configured else None,
            runtime_verified=False,
        )
        for item in registry().entries()
    ]


def suggestions(
    root: Path, inventory: dict[str, Any], history: dict[str, Any]
) -> list[dict[str, Any]]:
    """Rank observed options only. These hints never select a target or grant access."""
    options: dict[str, dict[str, Any]] = {}

    def add(objective: str, basis: str) -> None:
        obj = options.setdefault(
            objective, dict(objective=objective, basis=[], execution="NOT_RUN")
        )
        obj["basis"].append(basis)

    if history["regressions"]:
        add("regression", "verified_failure_and_retest")
    if inventory["tests"]:
        add("project", "detected_tests")
    if inventory["candidate_gets"]:
        add("api", "observed_contract_get")
    for entry in describe(root):
        if entry["configured"] and entry["dependency_present"] and entry["objective"]:
            add(entry["objective"], "bound_" + entry["id"])
    if inventory["signals"]["browser_checks"]:
        add("discover", "browser_tool_detected")
    return list(options.values())
