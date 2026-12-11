from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection
from testos_contracts import AuditEvent, DriverSettings, ExecutionBinding

from .models import DriverNodeModel, DriverSettingsModel, DriverTaskModel, RunModel
from .repository import _audit_model
from .session import SessionLocal, engine
from .tenancy import tenant_scope


def publish_node(node_id: str, platform: str, drivers: list[dict[str, Any]]) -> None:
    with SessionLocal() as session:
        model = session.get(DriverNodeModel, node_id)
        if model is None:
            model = DriverNodeModel(
                id=node_id, platform=platform, drivers=drivers, heartbeat_at=datetime.now(UTC)
            )
            session.add(model)
        else:
            model.platform = platform
            model.drivers = drivers
            model.heartbeat_at = datetime.now(UTC)
        session.commit()


def list_nodes() -> list[dict[str, Any]]:
    with SessionLocal() as session:
        return [
            {
                "id": m.id,
                "platform": m.platform,
                "heartbeat_at": m.heartbeat_at,
                "drivers": m.drivers,
            }
            for m in session.scalars(select(DriverNodeModel)).all()
        ]


def get_driver_settings(tenant_id: str, driver_id: str) -> DriverSettings:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(DriverSettingsModel, (tenant_id, driver_id))
        return DriverSettings.model_validate(model.settings) if model else DriverSettings()


def save_driver_settings(
    tenant_id: str, driver_id: str, settings: DriverSettings, event: AuditEvent
) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"driver-control:{tenant_id}:{driver_id}"},
        )
        model = session.get(DriverSettingsModel, (tenant_id, driver_id))
        if model:
            model.settings = settings.model_dump(mode="json")
        else:
            session.add(
                DriverSettingsModel(
                    tenant_id=tenant_id,
                    driver_id=driver_id,
                    settings=settings.model_dump(mode="json"),
                )
            )
        audit, _ = _audit_model(session, event)
        session.add(audit)
        session.commit()


def create_driver_task(
    tenant_id: str, node_id: str, driver_id: str, event: AuditEvent
) -> dict[str, Any]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = DriverTaskModel(
            id=str(uuid4()),
            tenant_id=tenant_id,
            node_id=node_id,
            driver_id=driver_id,
            status="PENDING",
            requested_at=datetime.now(UTC),
        )
        session.add(model)
        audit, _ = _audit_model(session, event)
        session.add(audit)
        session.commit()
        return _task(model)


def _task(model: DriverTaskModel) -> dict[str, Any]:
    return {
        "id": model.id,
        "tenant_id": model.tenant_id,
        "node_id": model.node_id,
        "driver_id": model.driver_id,
        "status": model.status,
        "result": model.result,
        "payload": model.payload,
        "requested_at": model.requested_at,
        "finished_at": model.finished_at,
    }


def get_driver_task(tenant_id: str, task_id: str) -> dict[str, Any] | None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(DriverTaskModel).where(
                DriverTaskModel.tenant_id == tenant_id, DriverTaskModel.id == task_id
            )
        )
        return _task(model) if model else None


def pending_driver_tasks(node_id: str) -> list[dict[str, Any]]:
    # Worker service role; tenant context is explicitly set for each tenant query.
    from .repository import _tenant_ids

    tasks: list[dict[str, Any]] = []
    for tenant_id in _tenant_ids():
        with tenant_scope(tenant_id), SessionLocal() as session:
            models = session.scalars(
                select(DriverTaskModel)
                .where(
                    DriverTaskModel.tenant_id == tenant_id,
                    DriverTaskModel.node_id == node_id,
                    DriverTaskModel.status == "PENDING",
                )
                .limit(10)
            ).all()
            tasks.extend(_task(m) for m in models)
    return tasks


def finish_driver_task(tenant_id: str, task_id: str, result: dict[str, Any]) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(DriverTaskModel, task_id)
        if model and model.status == "PENDING":
            model.result = result
            model.status = "SUCCEEDED" if result.get("available") else "FAILED"
            model.finished_at = datetime.now(UTC)
            session.commit()


def claim_bound_run(tenant_id: str, run_id: str, binding: ExecutionBinding) -> str:
    with tenant_scope(tenant_id), SessionLocal() as session:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"driver-control:{tenant_id}:{binding.driver_id}"},
        )
        from .driver_lifecycle import control_lock, validate_installation

        control_lock(session, tenant_id, binding.driver_id, binding.node_id)
        validate_installation(session, tenant_id, binding)
        settings_model = session.get(DriverSettingsModel, (tenant_id, binding.driver_id))
        settings = (
            DriverSettings.model_validate(settings_model.settings)
            if settings_model
            else DriverSettings()
        )
        if not settings.enabled:
            raise PermissionError("driver is disabled for new executions")
        run = session.scalar(
            select(RunModel)
            .where(RunModel.id == run_id, RunModel.tenant_id == tenant_id)
            .with_for_update()
        )
        if run is None or run.execution_status != "PENDING":
            return "NOT_PENDING"
        count = (
            session.scalar(
                select(func.count())
                .select_from(RunModel)
                .where(
                    RunModel.tenant_id == tenant_id,
                    RunModel.execution_status == "RUNNING",
                    RunModel.execution_binding["driver_id"].as_string() == binding.driver_id,
                )
            )
            or 0
        )
        limit = min(
            settings.limits.max_parallel_runs, binding.configuration.limits.max_parallel_runs
        )
        if count >= limit:
            return "BUSY"
        run.execution_status = "RUNNING"
        run.started_at = datetime.now(UTC)
        session.commit()
        return "CLAIMED"


def acquire_node_lease(node_id: str) -> Connection:
    connection = engine.connect()
    held = connection.scalar(
        text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": "driver-node:" + node_id}
    )
    if not held:
        connection.close()
        raise RuntimeError(f"another Worker already owns node {node_id}")
    # The advisory lock is session-scoped. End the transaction so DBOS can
    # create indexes concurrently during startup while the node stays leased.
    connection.commit()
    return connection


def reconcile_node_runs(node_id: str) -> None:
    from .repository import _tenant_ids

    for tenant_id in _tenant_ids():
        with tenant_scope(tenant_id), SessionLocal() as session:
            runs = session.scalars(
                select(RunModel).where(
                    RunModel.tenant_id == tenant_id,
                    RunModel.execution_status == "RUNNING",
                    RunModel.execution_binding["node_id"].as_string() == node_id,
                )
            ).all()
            for run in runs:
                run.execution_status = "UNKNOWN"
                run.validity = "INVALID"
                run.outcome = "NOT_ASSESSED"
                run.release_decision = "UNDECIDED"
                run.reasons = [
                    "execution node restarted; refusing to repeat unknown external side effects"
                ]
                run.finished_at = datetime.now(UTC)
            session.commit()
