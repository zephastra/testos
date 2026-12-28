"""Declare observable technical requirements once, shared by MCP and the CLI."""

from __future__ import annotations

from typing import Any

from testos_driver_sdk.capabilities import Capability
from testos_driver_sdk.method_contract import MethodContract


def contract(item: Capability) -> dict[str, Any]:
    if item.contract:
        return item.contract.describe()
    name = item.id
    objective = item.objective

    def describe(
        inputs: str, permissions: str, effects: str, evidence: str, recovery: str
    ) -> dict[str, Any]:
        return MethodContract(
            tuple(inputs.split()),
            tuple(permissions.split()),
            tuple(effects.split()),
            tuple(evidence.split()),
            recovery,
        ).describe()

    if name == "sample_process":
        return describe(
            "pid profile sample_budget new_file",
            "inspect_process create_file",
            "local_file",
            "rss threads handles",
            "close_handle",
        )
    if name == "delivery_trace":
        return describe(
            "independent_reference database message cache worker deadline",
            "read_files",
            "read_only",
            "correlation loss duplicates latency",
            "no_changes",
        )
    if name == "outage_trace":
        return describe(
            "independent_reference strategy faults",
            "read_files create_temp_db loopback_tcp_if_requested",
            "isolated_sqlite local_worker optional_loopback",
            "timeout disconnect effects probe cleanup",
            "discard_copy",
        )
    if name == "recovery_trace":
        return describe(
            "independent_reference strategy cuts",
            "read_files create_temp_db",
            "isolated_sqlite",
            "checkpoint balance events cleanup",
            "discard_copy",
        )
    if name.endswith("_trace"):
        return describe(
            "independent_reference candidate limit",
            "read_files",
            "local_compute"
            if name in {"mujoco_trace", "sweep_trace", "route_trace"}
            else "read_only",
            name + " measurements receipt",
            "fresh_world"
            if name in {"motion_trace", "mujoco_trace", "sweep_trace", "route_trace"}
            else "no_changes",
        )
    if name == "grpc_observer":
        return describe(
            "isolated_read_only_rpc synthetic_request expected_sha256 deadline_ms",
            "invoke_reviewed_loopback_rpc",
            "one_unary_request",
            "response_bytes digest_match",
            "close_connection",
        )
    if item.kind == "observer":
        return describe(
            "observer_profile projection",
            "read_local_service",
            "bounded_observation",
            name + " sampled_state",
            "close_connection",
        )
    if name in {
        "managed_api_flow",
        "cited_api_journey",
        "concurrent_api_sequence",
        "row_consistency",
    }:
        return describe(
            "loopback_contract isolated_copy effects independent_expectations",
            "send_requests write_fixture",
            "mutations possible_duplicates",
            "http_status row_diff overlap recovery",
            "restore_copy_or_require_operator",
        )
    if objective in {"load", "soak"}:
        return describe(
            "loopback_target budget performance_goal",
            "generate_load",
            "bounded_traffic",
            "latency errors throughput",
            "stop_load_verify_target",
        )
    if objective in {"web", "ui", "discover", "interact", "form", "expand"}:
        return describe(
            "browser_target allowed_actions",
            "browse approved_controls",
            "page_requests possible_changes",
            "page_coverage interactions",
            "close_browser_verify_copy",
        )
    if objective in {"project", "changes", "examples", "requirement"}:
        return describe(
            "project trusted_sources",
            "execute_project",
            "code_execution",
            "test_results failures",
            "isolated_workspace",
        )
    if objective in {"eventual", "queue"}:
        return describe(
            "observer_profile deadline",
            "read_local_service",
            "bounded_observation",
            "delivery timing",
            "close_connection",
        )
    if objective == "api":
        return describe(
            "loopback_target expectation", "get", "http_requests", "status fields", "verify_target"
        )
    if objective in {"state", "data"} or name in {"postgresql_projection", "mysql_projection"}:
        return describe(
            "reference candidate projection",
            "read_approved_data",
            "plan_dependent",
            "difference",
            "verify_plan_cleanup",
        )
    return describe(
        "reviewed_plan",
        "inspect_specific_scope",
        "plan_dependent",
        "scoped_receipt",
        "verify_plan_cleanup",
    )
