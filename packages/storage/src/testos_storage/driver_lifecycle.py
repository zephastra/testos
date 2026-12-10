from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from testos_contracts import AuditEvent

from .models import (
    DriverInstallationModel,
    DriverTaskModel,
    NodeAccessModel,
    RunModel,
    ScenarioModel,
)
from .repository import _audit_model
from .session import SessionLocal
from .tenancy import tenant_scope


def control_lock(session: Session, tenant: str, driver: str, node: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"driver-control:{tenant}:{driver}"},
    )
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"driver-node-control:{tenant}:{node}"},
    )


def installation_dict(m: DriverInstallationModel) -> dict[str, Any]:
    return {
        k: getattr(m, k)
        for k in (
            "id",
            "tenant_id",
            "driver_id",
            "node_id",
            "version",
            "revision",
            "enabled",
            "status",
            "configuration",
            "probe",
            "updated_at",
        )
    }


def installations(tenant: str, node: str | None = None) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as s:
        query = select(DriverInstallationModel).where(
            DriverInstallationModel.tenant_id == tenant, DriverInstallationModel.status != "REMOVED"
        )
        if node:
            query = query.where(DriverInstallationModel.node_id == node)
        return [installation_dict(m) for m in s.scalars(query)]


def get_installation(tenant: str, installation_id: str) -> dict[str, Any] | None:
    with tenant_scope(tenant), SessionLocal() as s:
        m = s.scalar(
            select(DriverInstallationModel).where(
                DriverInstallationModel.tenant_id == tenant,
                DriverInstallationModel.id == installation_id,
            )
        )
        return installation_dict(m) if m else None


def node_access(tenant: str) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as s:
        return [
            {"id": m.node_id, "name": m.name, "enabled": m.enabled}
            for m in s.scalars(select(NodeAccessModel).where(NodeAccessModel.tenant_id == tenant))
        ]


def _audit(s: Session, event: AuditEvent) -> None:
    m, _ = _audit_model(s, event)
    s.add(m)


def _impact(s: Session, tenant: str, driver: str, node: str | None) -> dict[str, Any]:
    scenarios = s.scalars(
        select(ScenarioModel).where(
            ScenarioModel.tenant_id == tenant, ScenarioModel.spec["executor"].as_string() == driver
        )
    ).all()
    # Legacy bindings are counted conservatively for every node.
    runs = s.scalars(select(RunModel).where(RunModel.tenant_id == tenant)).all()
    linked = [
        r
        for r in runs
        if (
            (r.execution_binding or {}).get("driver_id") == driver
            and (node is None or (r.execution_binding or {}).get("node_id") == node)
        )
        or (not r.execution_binding and r.scenario_id in {m.id for m in scenarios})
    ]
    return {
        "scenarios": [m.id for m in scenarios],
        "pending_runs": [r.id for r in linked if r.execution_status == "PENDING"],
        "running_runs": [r.id for r in linked if r.execution_status == "RUNNING"],
        "historical_runs": sum(r.execution_status not in ("PENDING", "RUNNING") for r in linked),
        "history_retained": True,
    }


def impact(tenant: str, driver: str, node: str | None = None) -> dict[str, Any]:
    with tenant_scope(tenant), SessionLocal() as s:
        return _impact(s, tenant, driver, node)


def save_node_access(tenant: str, node: str, name: str, enabled: bool, event: AuditEvent) -> None:
    with tenant_scope(tenant), SessionLocal() as s:
        s.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"driver-node-control:{tenant}:{node}"},
        )
        m = s.get(NodeAccessModel, (tenant, node))
        if m:
            m.name = name
            m.enabled = enabled
        else:
            s.add(NodeAccessModel(tenant_id=tenant, node_id=node, name=name, enabled=enabled))
        _audit(s, event)
        s.commit()


def save_installation(
    tenant: str,
    driver: str,
    node: str,
    version: str,
    configuration: dict[str, str],
    event: AuditEvent,
) -> dict[str, Any]:
    with tenant_scope(tenant), SessionLocal() as s:
        control_lock(s, tenant, driver, node)
        access = s.get(NodeAccessModel, (tenant, node))
        if not access:
            raise ValueError("请先将执行节点接入当前空间")
        if _impact(s, tenant, driver, node)["running_runs"]:
            raise ValueError("驱动正在执行任务，完成后才能修改配置或升级")
        m = s.scalar(
            select(DriverInstallationModel)
            .where(
                DriverInstallationModel.tenant_id == tenant,
                DriverInstallationModel.driver_id == driver,
                DriverInstallationModel.node_id == node,
            )
            .with_for_update()
        )
        if m:
            m.revision += 1
            m.version = version
            m.configuration = configuration
            m.status = "DRAFT"
            m.enabled = False
            m.probe = None
            m.updated_at = datetime.now(UTC)
        else:
            m = DriverInstallationModel(
                id=str(uuid4()),
                tenant_id=tenant,
                driver_id=driver,
                node_id=node,
                version=version,
                configuration=configuration,
                revision=1,
                status="DRAFT",
                enabled=False,
                updated_at=datetime.now(UTC),
            )
            s.add(m)
        _audit(s, event)
        s.commit()
        return installation_dict(m)


def installation_action(
    tenant: str, installation_id: str, action: str, event: AuditEvent, acknowledge: bool = False
) -> dict[str, Any]:
    with tenant_scope(tenant), SessionLocal() as s:
        m = s.scalar(
            select(DriverInstallationModel).where(
                DriverInstallationModel.tenant_id == tenant,
                DriverInstallationModel.id == installation_id,
            )
        )
        if not m or m.status == "REMOVED":
            raise ValueError("接入记录不存在或已移除")
        control_lock(s, tenant, m.driver_id, m.node_id)
        s.refresh(m)
        if m.status == "REMOVED":
            raise ValueError("驱动已移除")
        affected = _impact(s, tenant, m.driver_id, m.node_id)
        if action == "remove":
            if affected["running_runs"] or affected["pending_runs"]:
                raise ValueError("存在排队或运行中的任务，暂时不能移除")
            if affected["scenarios"] and not acknowledge:
                raise ValueError("请确认关联场景可能无法运行后再移除")
            m.status = "REMOVED"
            m.enabled = False
            m.revision += 1
        elif action == "enable":
            if m.status != "READY":
                raise ValueError("请先通过当前配置的引擎自检")
            m.enabled = True
        elif action == "disable":
            m.enabled = False
        elif action == "check":
            if m.status == "CHECKING":
                raise ValueError("已有自检正在执行")
            m.status = "CHECKING"
            m.enabled = False
            task = DriverTaskModel(
                id=str(uuid4()),
                tenant_id=tenant,
                node_id=m.node_id,
                driver_id=m.driver_id,
                status="PENDING",
                requested_at=datetime.now(UTC),
                payload={"installation_id": m.id, "revision": m.revision},
            )
            s.add(task)
        else:
            raise ValueError("不支持的驱动操作")
        m.updated_at = datetime.now(UTC)
        _audit(s, event)
        s.commit()
        result = installation_dict(m)
        if action == "check":
            result["task_id"] = task.id
        return result


def complete_installation_check(
    tenant: str, installation_id: str, revision: int, probe: dict[str, Any]
) -> None:
    with tenant_scope(tenant), SessionLocal() as s:
        m = s.scalar(
            select(DriverInstallationModel)
            .where(
                DriverInstallationModel.tenant_id == tenant,
                DriverInstallationModel.id == installation_id,
            )
            .with_for_update()
        )
        if m and m.revision == revision and m.status == "CHECKING":
            m.status = (
                "READY"
                if probe.get("available") and probe.get("version") and probe.get("fingerprint")
                else "FAILED"
            )
            m.probe = probe
            m.updated_at = datetime.now(UTC)
            s.commit()


def validate_installation(s: Session, tenant: str, binding: Any) -> None:
    if not binding.installation_id:
        return
    m = s.scalar(
        select(DriverInstallationModel).where(
            DriverInstallationModel.tenant_id == tenant,
            DriverInstallationModel.id == binding.installation_id,
        )
    )
    access = s.get(NodeAccessModel, (tenant, binding.node_id))
    if not access or not access.enabled:
        raise PermissionError("执行节点未接入或已停用")
    if not m or m.status != "READY" or not m.enabled:
        raise PermissionError("驱动未通过自检、已停用或已移除")
    if (
        m.revision != binding.installation_revision
        or m.configuration != binding.engine_configuration
        or m.version != binding.driver_version
        or m.driver_id != binding.driver_id
        or m.node_id != binding.node_id
    ):
        raise PermissionError("驱动接入配置已变更，请重新提交运行")


def refresh_node_installations(node: str, registry: Any) -> None:
    from .repository import _tenant_ids

    for tenant in _tenant_ids():
        for installation in installations(tenant, node):
            if installation["status"] != "READY":
                continue
            version = None
            try:
                version = registry.manifest(installation["driver_id"]).version
                probe = (
                    registry.create(installation["driver_id"], installation["configuration"])
                    .probe()
                    .model_dump(mode="json")
                )
            except Exception as exc:
                probe = {"available": False, "reason": f"engine probe failed: {type(exc).__name__}"}
            previous = installation["probe"] or {}
            changed = (
                not probe.get("available")
                or probe.get("fingerprint") != previous.get("fingerprint")
                or probe.get("version") != previous.get("version")
                or version != installation["version"]
            )
            if not changed:
                continue
            with tenant_scope(tenant), SessionLocal() as s:
                m = s.scalar(
                    select(DriverInstallationModel)
                    .where(
                        DriverInstallationModel.tenant_id == tenant,
                        DriverInstallationModel.id == installation["id"],
                    )
                    .with_for_update()
                )
                if m and m.revision == installation["revision"] and m.status == "READY":
                    m.status = "FAILED"
                    m.enabled = False
                    m.probe = {
                        **probe,
                        "available": False,
                        "reason": "引擎不可用或版本已变化，请重新自检",
                    }
                    m.updated_at = datetime.now(UTC)
                    s.commit()


def remove_node_access(tenant: str, node: str, event: AuditEvent) -> None:
    with tenant_scope(tenant), SessionLocal() as s:
        s.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"driver-node-control:{tenant}:{node}"},
        )
        connections = s.scalars(
            select(DriverInstallationModel).where(
                DriverInstallationModel.tenant_id == tenant,
                DriverInstallationModel.node_id == node,
                DriverInstallationModel.status != "REMOVED",
            )
        ).all()
        if connections:
            raise ValueError("请先移除此节点在当前空间的驱动连接")
        active = s.scalars(
            select(RunModel).where(
                RunModel.tenant_id == tenant,
                RunModel.execution_status.in_(["PENDING", "RUNNING"]),
                RunModel.execution_binding["node_id"].as_string() == node,
            )
        ).all()
        if active:
            raise ValueError("此节点存在排队或运行中的任务")
        m = s.get(NodeAccessModel, (tenant, node))
        if not m:
            raise ValueError("节点尚未接入当前空间")
        s.delete(m)
        _audit(s, event)
        s.commit()
