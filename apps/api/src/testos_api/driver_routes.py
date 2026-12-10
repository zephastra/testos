import hashlib
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from testos_contracts import (
    AccessContext,
    AccessDecision,
    AuditEvent,
    DriverSettings,
    ExecutionBinding,
    Permission,
    ResourceKind,
    ResourceRef,
)
from testos_driver_sdk import discover_drivers
from testos_policy import authorize
from testos_storage import append_audit_event
from testos_storage.driver_lifecycle import (
    get_installation,
    impact,
    installation_action,
    installations,
    node_access,
    save_installation,
    save_node_access,
)
from testos_storage.drivers import (
    create_driver_task,
    get_driver_settings,
    get_driver_task,
    list_nodes,
    save_driver_settings,
)

from .dependencies import get_access_context

router = APIRouter()
registry = discover_drivers()
STALE_SECONDS = 20


def _check(context: AccessContext, permission: Permission, driver_id: str) -> None:
    resource = ResourceRef(kind=ResourceKind.DRIVER, id=driver_id, tenant_id=context.tenant_id)
    decision = authorize(context, permission, resource)
    if decision.decision != AccessDecision.ALLOW:
        append_audit_event(_event(context, driver_id, "driver.access_denied", decision.decision))
        raise HTTPException(status_code=403, detail=decision.reason)


def _event(
    context: AccessContext,
    driver_id: str,
    action: str,
    decision: AccessDecision = AccessDecision.ALLOW,
) -> AuditEvent:
    return AuditEvent(
        event_id=str(uuid4()),
        tenant_id=context.tenant_id,
        actor_principal_id=context.principal_id,
        actor_kind=context.principal_kind,
        action=action,
        resource=ResourceRef(kind=ResourceKind.DRIVER, id=driver_id, tenant_id=context.tenant_id),
        decision=decision,
    )


def _online(node: dict[str, Any]) -> bool:
    return bool((datetime.now(UTC) - node["heartbeat_at"]).total_seconds() <= STALE_SECONDS)


def package_catalog(tenant_id: str) -> list[dict[str, Any]]:
    nodes = list_nodes()
    manifests = {name: registry.manifest(name).model_dump(mode="json") for name in registry.list()}
    for node in nodes:
        for driver in node["drivers"]:
            manifests.setdefault(driver["manifest"]["id"], driver["manifest"])
    result = []
    for name, manifest in sorted(manifests.items()):
        settings = get_driver_settings(tenant_id, name)
        locations = []
        for node in nodes:
            for item in node["drivers"]:
                if item["manifest"]["id"] == name:
                    locations.append(
                        {
                            "id": node["id"],
                            "platform": node["platform"],
                            "heartbeat_at": node["heartbeat_at"],
                            "online": _online(node),
                            "manifest_version": item["manifest"]["version"],
                            "probe": item["probe"],
                        }
                    )
        availability = (
            "DISABLED"
            if not settings.enabled
            else "READY"
            if any(node["online"] and node["probe"].get("available") for node in locations)
            else "UNAVAILABLE"
            if any(node["online"] for node in locations)
            else "NO_NODE"
        )
        result.append(
            {
                "manifest": manifest,
                "settings": settings.model_dump(mode="json"),
                "nodes": locations,
                "availability": availability,
                "registered": True,
            }
        )
    for name, error in registry.errors.items():
        result.append(
            {
                "manifest": {"id": name, "name": name, "version": "unknown", "kinds": []},
                "settings": get_driver_settings(tenant_id, name).model_dump(mode="json"),
                "nodes": [],
                "registered": False,
                "availability": "UNAVAILABLE",
                "error": error,
            }
        )
    return result


def driver_catalog(tenant_id: str) -> list[dict[str, Any]]:
    connections = installations(tenant_id)
    access = {n["id"]: n for n in node_access(tenant_id)}
    result = []
    for package in package_catalog(tenant_id):
        rows = []
        for installation in connections:
            if installation["driver_id"] != package["manifest"]["id"]:
                continue
            location = next(
                (n for n in package["nodes"] if n["id"] == installation["node_id"]), None
            )
            available = bool(
                location
                and location["online"]
                and location["manifest_version"] == installation["version"]
                and access.get(installation["node_id"], {}).get("enabled")
            )
            probe = installation["probe"] or {}
            ready = bool(
                available
                and installation["status"] == "READY"
                and installation["enabled"]
                and probe.get("available")
                and probe.get("version")
                and probe.get("fingerprint")
            )
            rows.append(
                {
                    **installation,
                    "online": bool(location and location["online"]),
                    "node_enabled": bool(access.get(installation["node_id"], {}).get("enabled")),
                    "usable": ready,
                }
            )
        if not rows:
            continue
        availability = (
            "DISABLED"
            if not package["settings"]["enabled"]
            else "READY"
            if any(r["usable"] for r in rows)
            else "CHECKING"
            if any(r["status"] == "CHECKING" for r in rows)
            else "DISABLED"
            if all(r["status"] == "READY" and not r["enabled"] for r in rows)
            else "NEEDS_CONFIGURATION"
        )
        result.append({**package, "installations": rows, "availability": availability})
    return result


def select_execution_binding(tenant_id: str, driver_id: str, kind: str) -> ExecutionBinding:
    settings = get_driver_settings(tenant_id, driver_id)
    if not settings.enabled:
        raise HTTPException(status_code=409, detail="driver is disabled for new runs")
    for driver in driver_catalog(tenant_id):
        if driver["manifest"]["id"] != driver_id or kind not in driver["manifest"]["kinds"]:
            continue
        for installation in driver["installations"]:
            if not installation["usable"]:
                continue
            probe = installation["probe"]
            return ExecutionBinding(
                driver_id=driver_id,
                driver_version=installation["version"],
                engine_version=probe["version"],
                engine_fingerprint=probe["fingerprint"],
                node_id=installation["node_id"],
                configuration=settings,
                configuration_hash=hashlib.sha256(settings.model_dump_json().encode()).hexdigest(),
                installation_id=installation["id"],
                installation_revision=installation["revision"],
                engine_configuration=installation["configuration"],
                bound_at=datetime.now(UTC),
            )
    raise HTTPException(
        status_code=503, detail="驱动尚未接入、未启用、未通过自检或没有可用的在线节点"
    )


@router.get("/drivers")
def drivers(context: Annotated[AccessContext, Depends(get_access_context)]) -> list[dict[str, Any]]:
    _check(context, Permission.DRIVER_READ, "catalog")
    return driver_catalog(context.tenant_id)


@router.put("/drivers/{driver_id}/settings")
def settings(
    driver_id: str,
    payload: DriverSettings,
    context: Annotated[AccessContext, Depends(get_access_context)],
) -> DriverSettings:
    _check(context, Permission.DRIVER_MANAGE, driver_id)
    if driver_id not in {item["manifest"]["id"] for item in driver_catalog(context.tenant_id)}:
        raise HTTPException(status_code=404, detail="driver not registered")
    save_driver_settings(
        context.tenant_id, driver_id, payload, _event(context, driver_id, "driver.settings_changed")
    )
    return payload


@router.post("/drivers/{driver_id}/self-check", status_code=202)
def self_check(
    driver_id: str, node_id: str, context: Annotated[AccessContext, Depends(get_access_context)]
) -> dict[str, Any]:
    _check(context, Permission.DRIVER_MANAGE, driver_id)
    found = any(
        node["id"] == node_id
        and _online(node)
        and any(item["manifest"]["id"] == driver_id for item in node["drivers"])
        for node in list_nodes()
    )
    if not found:
        raise HTTPException(status_code=409, detail="driver node is offline or not registered")
    return create_driver_task(
        context.tenant_id,
        node_id,
        driver_id,
        _event(context, driver_id, "driver.self_check_requested"),
    )


@router.get("/driver-checks/{task_id}")
def check_result(
    task_id: str, context: Annotated[AccessContext, Depends(get_access_context)]
) -> dict[str, Any]:
    _check(context, Permission.DRIVER_READ, "self-check")
    task = get_driver_task(context.tenant_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="self-check not found")
    return task


class ConnectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    driver_id: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    node_id: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    configuration: dict[str, str] = Field(default_factory=dict)


class ConnectionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern=r"^(check|enable|disable|remove)$")
    acknowledge: bool = False


class NodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
    name: str = Field(min_length=1, max_length=128)
    enabled: bool = True


@router.get("/driver-packages")
def packages(
    context: Annotated[AccessContext, Depends(get_access_context)],
) -> list[dict[str, Any]]:
    _check(context, Permission.DRIVER_READ, "catalog")
    return package_catalog(context.tenant_id)


@router.post("/driver-connections", status_code=201)
def connect(
    payload: ConnectionRequest, context: Annotated[AccessContext, Depends(get_access_context)]
) -> dict[str, Any]:
    _check(context, Permission.DRIVER_MANAGE, payload.driver_id)
    found = any(
        p["manifest"]["id"] == payload.driver_id
        and any(
            n["id"] == payload.node_id and n["manifest_version"] == payload.version
            for n in p["nodes"]
        )
        for p in package_catalog(context.tenant_id)
    )
    if not found:
        raise HTTPException(
            status_code=422, detail="该节点尚未上报指定版本的适配器，请先在节点安装提供的驱动包"
        )
    if set(payload.configuration) - {"executable_path"}:
        raise HTTPException(status_code=422, detail="当前驱动仅支持引擎可执行文件路径配置")
    if any(not value.strip() or len(value) > 2048 for value in payload.configuration.values()):
        raise HTTPException(status_code=422, detail="引擎路径不能为空或过长")
    try:
        return save_installation(
            context.tenant_id,
            payload.driver_id,
            payload.node_id,
            payload.version,
            payload.configuration,
            _event(context, payload.driver_id, "driver.connected"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/drivers/{driver_id}/impact")
def removal_impact(
    driver_id: str,
    context: Annotated[AccessContext, Depends(get_access_context)],
    node_id: str | None = None,
) -> dict[str, Any]:
    _check(context, Permission.DRIVER_MANAGE, driver_id)
    connections = [i for i in installations(context.tenant_id) if i["driver_id"] == driver_id]
    return {
        **impact(context.tenant_id, driver_id, node_id),
        "other_connections": sum(
            i["node_id"] != node_id and i["enabled"] and i["status"] == "READY" for i in connections
        ),
        "scope": "current_workspace",
        "system_package_preserved": True,
    }


@router.post("/driver-connections/{installation_id}/actions")
def connection_action(
    installation_id: str,
    payload: ConnectionAction,
    context: Annotated[AccessContext, Depends(get_access_context)],
) -> dict[str, Any]:
    _check(context, Permission.DRIVER_MANAGE, installation_id)
    installation = get_installation(context.tenant_id, installation_id)
    if not installation or installation["status"] == "REMOVED":
        raise HTTPException(status_code=404, detail="接入记录不存在")
    if payload.action == "check" and not any(
        n["id"] == installation["node_id"] and _online(n) for n in list_nodes()
    ):
        raise HTTPException(status_code=409, detail="节点当前离线，可保留配置，待上线后自检")
    try:
        return installation_action(
            context.tenant_id,
            installation_id,
            payload.action,
            _event(context, installation["driver_id"], "driver." + payload.action),
            payload.acknowledge,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/execution-nodes")
def execution_nodes(
    context: Annotated[AccessContext, Depends(get_access_context)],
) -> list[dict[str, Any]]:
    _check(context, Permission.DRIVER_READ, "nodes")
    observed = {n["id"]: n for n in list_nodes()}
    access = {n["id"]: n for n in node_access(context.tenant_id)}
    connected = installations(context.tenant_id)
    result = []
    for node_id in sorted(set(observed) | set(access)):
        node = observed.get(node_id)
        result.append(
            {
                "id": node_id,
                "name": access.get(node_id, {}).get("name", node_id),
                "attached": node_id in access,
                "enabled": access.get(node_id, {}).get("enabled", False),
                "online": bool(node and _online(node)),
                "platform": node["platform"] if node else None,
                "heartbeat_at": node["heartbeat_at"] if node else None,
                "drivers": node["drivers"] if node else [],
                "connections": [c for c in connected if c["node_id"] == node_id],
            }
        )
    return result


@router.put("/execution-nodes")
def attach_node(
    payload: NodeRequest, context: Annotated[AccessContext, Depends(get_access_context)]
) -> dict[str, Any]:
    _check(context, Permission.DRIVER_MANAGE, "nodes")
    save_node_access(
        context.tenant_id,
        payload.id,
        payload.name,
        payload.enabled,
        _event(context, "nodes", "node.configured"),
    )
    return payload.model_dump()


@router.delete("/execution-nodes/{node_id}")
def detach_node(
    node_id: str, context: Annotated[AccessContext, Depends(get_access_context)]
) -> dict[str, str]:
    from testos_storage.driver_lifecycle import remove_node_access

    _check(context, Permission.DRIVER_MANAGE, "nodes")
    try:
        remove_node_access(context.tenant_id, node_id, _event(context, "nodes", "node.detached"))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "detached"}
