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
        brokers,
        business_check,
        concurrent_method,
        consistency_method,
        delivery_check,
        file_checks,
        monitors,
        mysql_reader,
        offline_methods,
        outage_check,
        physics_trace,
        postgres_reader,
        queue_method,
        recovery_check,
        redis_reader,
        resource_trace,
        schema_samples,
        stress_checks,
        transfer_check,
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
        "change_selection": "changes",
        "requirement_selection": "requirement",
        "expression_examples": "examples",
        "documented_rule": "contract",
        "verified_template": "reuse",
        "api": "api",
        "managed_api_flow": "flow",
        "cited_api_journey": "journey",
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
        "latency_trace": "trace",
        "queue_trace": "trace",
        "sequence_trace": "trace",
        "process_trace": "trace",
        "overlap": "state",
        "repeated_state": "state",
        "response_records": None,
    }
    aliases = {"json-records": "json", "csv-export": "csv"}
    return CapabilityRegistry(
        Capability("route_trace", "method", "1", "trace", lambda: physics_trace.route, "mujoco"),
        Capability("mujoco_trace", "method", "1", "trace", lambda: physics_trace.observe, "mujoco"),
        Capability("sample_process", "method", "1", None, dependency="psutil"),
        Capability("sustained_trace", "method", "1", "trace", lambda: stress_checks.sustained),
        Capability("endurance_trace", "method", "1", "trace", lambda: stress_checks.soak),
        Capability("sweep_trace", "method", "1", "trace", lambda: stress_checks.sweep, "mujoco"),
        Capability("resources_trace", "method", "1", "trace", lambda: resource_trace.observe),
        Capability("delivery_trace", "method", "1", "trace", lambda: delivery_check.observe),
        Capability("outage_trace", "method", "1", "trace", lambda: outage_check.observe),
        Capability("transfer_trace", "method", "1", "trace", lambda: transfer_check.observe),
        Capability("recovery_trace", "method", "1", "trace", lambda: recovery_check.observe),
        Capability("reconcile_trace", "method", "1", "trace", lambda: business_check.reconcile),
        Capability("motion_trace", "method", "1", "trace", lambda: offline_methods.motion),
        Capability(
            "idempotency_trace", "method", "1", "trace", lambda: offline_methods.idempotency
        ),
        Capability("api_shape_trace", "method", "1", "trace", lambda: offline_methods.api_shape),
        Capability(
            "schemathesis_samples",
            "method",
            "1",
            None,
            lambda: schema_samples.generate,
            "schemathesis",
        ),
        Capability(
            "websocket_observer",
            "observer",
            "1",
            "websocket",
            lambda: monitors.websocket,
            monitors.DEPENDENCIES["websocket"],
            lambda root: monitors.present(root, "websocket"),
        ),
        Capability(
            "grpc_observer",
            "observer",
            "1",
            "grpc",
            lambda: monitors.grpc_unary,
            "grpc",  # grpcio distribution exposes the grpc module.
            lambda root: monitors.present(root, "grpc"),
        ),
        Capability(
            "mongodb_observer",
            "observer",
            "1",
            "mongodb",
            lambda: monitors.mongodb,
            monitors.DEPENDENCIES["mongodb"],
            lambda root: monitors.present(root, "mongodb"),
        ),
        Capability(
            "docker_observer",
            "observer",
            "1",
            "docker",
            lambda: monitors.docker,
            monitors.DEPENDENCIES["docker"],
            lambda root: monitors.present(root, "docker"),
        ),
        Capability(
            "rabbitmq_observer",
            "observer",
            "1",
            "rabbitmq",
            lambda: brokers.rabbitmq,
            configured=lambda root: brokers.present(root, "rabbitmq"),
        ),
        Capability(
            "kafka_observer",
            "observer",
            "1",
            "kafka",
            lambda: brokers.kafka,
            configured=lambda root: brokers.present(root, "kafka"),
        ),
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


def compatibility(item: Capability) -> dict[str, Any]:
    from importlib.metadata import PackageNotFoundError, version

    if item.id not in ("sweep_trace", "mujoco_trace", "route_trace"):
        return {}
    try:
        present = version("mujoco")
    except PackageNotFoundError:
        present = None
    return dict(requires_version="3.3.7", compatible=item.installed and present == "3.3.7")


def describe(root: Path) -> list[dict[str, Any]]:
    from .capability_contracts import contract
    from .observer_plugins import bundled, status

    observers = bundled()
    return [
        dict(
            id=item.id,
            installation=status(root, item.id) if item.id in observers else "builtin",
            kind=item.kind,
            version=item.version,
            contract=contract(item),
            **compatibility(item),
            dependency=item.dependency,
            objective=item.objective,
            dependency_present=item.installed if item.factory or item.dependency else None,
            configured=item.configured(root) if item.configured else None,
            runtime_verified=False,
        )
        for item in registry().entries()
    ]


def actions(
    guide: dict[str, Any], entries: list[dict[str, Any]], binding: str
) -> list[dict[str, Any]]:
    """Describe observed choices. Only the caller interprets the user's goal."""
    from .project_scan import fingerprint

    result = []
    for choice in guide["choices"]:
        args = choice["arguments"]
        goal = args["objective"]
        methods = set(choice.get("methods", []))
        if goal in ("reuse", "regression"):
            # Recorded plan stages and registry IDs are distinct for some methods.
            by_stage = {
                "flow": "managed_api_flow",
                "contract": "documented_rule",
                "examples": "expression_examples",
            }
            methods = {by_stage.get(name, name) for name in methods}
        if goal == "pack":
            methods = {
                c["method"]
                for c in guide["pack"]["checks"]
                if c["required"] or c["index"] in args["operations"]
            }
        if goal == "trace":
            methods = set(choice["basis"])
        matches = [
            entry
            for entry in entries
            if (entry["id"] in methods if methods else entry["objective"] == goal)
        ]
        needs = set(choice["needs"])
        contracts = [item["contract"] for item in matches]
        resources = sorted({effect for contract in contracts for effect in contract["effects"]})
        for entry in matches:
            if entry["installation"] not in ("builtin", "active"):
                needs.add("install_compatible_observer")
            if entry["dependency_present"] is False or entry.get("compatible") is False:
                needs.add("verify_runtime_dependency")
        if not matches or methods - {item["id"] for item in matches}:
            needs.add("review_specific_plan")
            resources.append("plan_dependent")
        option = dict(
            arguments=args,
            basis=choice["basis"],
            prerequisites=sorted(needs),
            methods=[item["id"] for item in matches],
            inputs=sorted({v for contract in contracts for v in contract["inputs"]}),
            permissions=sorted({v for contract in contracts for v in contract["permissions"]}),
            evidence=sorted({v for contract in contracts for v in contract["evidence"]}),
            contracts_resolved=bool(matches)
            and not bool(methods - {item["id"] for item in matches}),
            cost=dict(attempts_per_approval=1, resources=resources, estimate="plan_dependent"),
            recovery=sorted({contract["recovery"] for contract in contracts}),
            execution="NOT_RUN",
            requires_review=True,
        )
        result.append(dict(option, pick=fingerprint([binding, option])))
    return result


def suggestions(
    root: Path,
    inventory: dict[str, Any],
    history: dict[str, Any],
    entries: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Rank observed options only. These hints never select a target or grant access."""
    options: dict[str, dict[str, Any]] = {}

    def add(objective: str, basis: str) -> None:
        obj = options.setdefault(
            objective, dict(objective=objective, basis=[], execution="NOT_RUN")
        )
        obj["basis"].append(basis)

    from .local_retest import read
    from .state_check import ERRORS
    from .trace_check import Limits

    try:
        trace = Limits.model_validate(read(root / "testos.json"))
        add("trace", trace.kind + "_trace")
    except ERRORS:
        pass
    if history["regressions"]:
        add("regression", "verified_failure_and_retest")
    if inventory["tests"]:
        add("project", "detected_tests")
    if inventory["candidate_gets"]:
        add("api", "observed_contract_get")
    entries = describe(root) if entries is None else entries
    for entry in entries:
        if (
            entry["configured"]
            and entry["dependency_present"]
            and entry["objective"]
            and entry["installation"] in ("active", "builtin")
            and (
                entry["objective"] not in ("eventual", "queue")
                or next(d["installation"] for d in entries if d["id"] == "redis_observer")
                == "active"
            )
        ):
            add(entry["objective"], "bound_" + entry["id"])
    if inventory["signals"]["browser_checks"]:
        add("discover", "browser_tool_detected")
    from .delivery_setup import HINTS

    tools = set(inventory["signals"]["tools"])
    if tools & {"react", "next", "vue", "svelte", "angular", "nuxt"}:
        add("discover", "frontend_dependency")
    if inventory["tests"]:
        add("changes", "dependency_and_history_analysis")
        if inventory["rules"]:
            add("requirement", "local_rule_and_tests")
    for objective, libraries in {
        "sequence": HINTS["mysql_live_projection"] | HINTS["postgresql_live_projection"],
        "eventual": HINTS["redis_observer"],
        "grpc": {"grpcio", "@grpc/grpc-js"},
        "websocket": {"ws", "websockets", "wsproto"},
        "mongodb": {"pymongo", "mongodb", "mongoose"},
        "docker": {"docker"},
        "rabbitmq": HINTS["rabbitmq_observer"],
        "kafka": HINTS["kafka_observer"],
    }.items():
        if tools & libraries and any(e.objective == objective for e in registry().entries()):
            add(objective, "manifest_hint_only")
            if objective in (
                "rabbitmq",
                "kafka",
                "eventual",
                "websocket",
                "grpc",
                "mongodb",
                "docker",
            ):
                observer = {"eventual": "redis"}.get(objective, objective) + "_observer"
                options[objective]["installation"] = next(
                    e["installation"] for e in entries if e["id"] == observer
                )
    for item in options.values():
        basis = item["basis"]
        item["needs"] = {
            "discover": ["reviewed_loopback_target"],
            "api": ["reviewed_loopback_target"],
            "requirement": ["local_rule_index"],
            "trace": ["independent_reference", "candidate_artifact"],
            "regression": ["verified_asset_id"],
        }.get(item["objective"], ["local_profile"] if basis == ["manifest_hint_only"] else [])
        if item.get("installation", "active") != "active":
            item["needs"].insert(0, "install_compatible_observer")
        item["needs"].append("operator_approval")
    return list(options.values())
