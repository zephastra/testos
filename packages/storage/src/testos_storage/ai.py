import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from cryptography.fernet import Fernet
from sqlalchemy import func, select, text
from testos_contracts import AuditEvent
from testos_contracts.ai import AIProviderInput, AITaskInput

from .models import AIProviderModel, AITaskModel
from .repository import _audit_model, _tenant_ids
from .session import SessionLocal
from .tenancy import tenant_scope


def cipher() -> Fernet:
    key = os.getenv("TESTOS_SECRET_KEY")
    if not key:
        raise ValueError("服务器未配置 TESTOS_SECRET_KEY，无法安全保存模型密钥")
    return Fernet(key.encode())


def save_provider(tenant: str, payload: AIProviderInput, event: AuditEvent) -> dict[str, Any]:
    cipher()
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(AIProviderModel, tenant)
        encrypted = None if payload.clear_key else row.encrypted_key if row else None
        if payload.api_key:
            encrypted = cipher().encrypt(payload.api_key.encode()).decode()
        configuration = {
            "base_url": payload.base_url.rstrip("/"),
            "model": payload.model,
            "max_output_tokens": payload.max_output_tokens,
            "max_daily_plans": payload.max_daily_plans,
            "revision": uuid4().hex,
        }
        if row:
            row.configuration = configuration
            row.encrypted_key = encrypted
        else:
            s.add(
                AIProviderModel(
                    tenant_id=tenant, configuration=configuration, encrypted_key=encrypted
                )
            )
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()
    return provider_info(tenant)


def provider_info(tenant: str) -> dict[str, Any]:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(AIProviderModel, tenant)
        return {
            "configured": bool(row),
            "encryption_ready": bool(os.getenv("TESTOS_SECRET_KEY")),
            "has_key": bool(row and row.encrypted_key),
            **(row.configuration if row else {}),
        }


def provider_credentials(tenant: str) -> tuple[dict[str, Any], str | None]:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(AIProviderModel, tenant)
        if not row:
            raise ValueError("尚未配置模型服务，请由管理员在 AI 设置中接入")
        return dict(row.configuration), cipher().decrypt(
            row.encrypted_key.encode()
        ).decode() if row.encrypted_key else None


def _record(m: AITaskModel) -> dict[str, Any]:
    return {
        "id": m.id,
        "tenant_id": m.tenant_id,
        "principal_id": m.principal_id,
        "node_id": m.node_id,
        "status": m.status,
        "data": m.data,
        "created_at": m.created_at,
        "updated_at": m.updated_at,
    }


def create_task(
    tenant: str,
    principal: str,
    node: str,
    request: AITaskInput,
    provider: dict[str, Any],
    event: AuditEvent,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    task_id = (
        str(uuid5(NAMESPACE_URL, tenant + ":" + principal + ":" + request.request_id))
        if request.request_id
        else str(uuid4())
    )
    with tenant_scope(tenant), SessionLocal() as s:
        s.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "ai-budget:" + tenant}
        )
        existing = s.get(AITaskModel, task_id)
        if existing:
            if (
                existing.tenant_id != tenant
                or existing.principal_id != principal
                or existing.data["request"] != request.model_dump(mode="json")
            ):
                raise ValueError("规划请求标识已用于不同内容")
            return _record(existing)
        used = (
            s.scalar(
                select(func.count())
                .select_from(AITaskModel)
                .where(
                    AITaskModel.tenant_id == tenant,
                    AITaskModel.created_at > now - timedelta(hours=24),
                )
            )
            or 0
        )
        if used >= provider.get("max_daily_plans", 20):
            raise ValueError(
                "已达到当前空间滚动 24 小时的 AI 规划任务上限；失败任务也计入，以防止重复调用和计费"
            )
        row = AITaskModel(
            id=task_id,
            tenant_id=tenant,
            principal_id=principal,
            node_id=node,
            status="QUEUED",
            data={
                "request": request.model_dump(mode="json"),
                "provider_revision": provider["revision"],
                "model": provider["model"],
                "events": [
                    {
                        "stage": "QUEUED",
                        "at": now.isoformat(),
                        "message": "已提交规划任务，尚未执行测试",
                    }
                ],
                "runs": [],
            },
            created_at=now,
            updated_at=now,
        )
        s.add(row)
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()
        return _record(row)


def get_task(tenant: str, task_id: str) -> dict[str, Any] | None:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.scalar(
            select(AITaskModel).where(AITaskModel.tenant_id == tenant, AITaskModel.id == task_id)
        )
        return _record(row) if row else None


def list_tasks(tenant: str, principal: str | None = None) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as s:
        query = (
            select(AITaskModel)
            .where(AITaskModel.tenant_id == tenant)
            .order_by(AITaskModel.created_at.desc())
            .limit(50)
        )
        if principal:
            query = query.where(AITaskModel.principal_id == principal)
        return [_record(row) for row in s.scalars(query)]


def claim_task(node: str) -> dict[str, Any] | None:
    for tenant in _tenant_ids():
        with tenant_scope(tenant), SessionLocal() as s:
            row = s.scalar(
                select(AITaskModel)
                .where(
                    AITaskModel.tenant_id == tenant,
                    AITaskModel.node_id == node,
                    AITaskModel.status == "QUEUED",
                )
                .order_by(AITaskModel.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row:
                row.status = "PLANNING"
                row.updated_at = datetime.now(UTC)
                s.commit()
                return _record(row)
    return None


def update_task(
    tenant: str, task_id: str, status: str, updates: dict[str, Any], message: str
) -> None:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.scalar(
            select(AITaskModel)
            .where(AITaskModel.tenant_id == tenant, AITaskModel.id == task_id)
            .with_for_update()
        )
        if row:
            now = datetime.now(UTC)
            data = {**row.data, **updates}
            data["events"] = [
                *row.data.get("events", []),
                {"stage": status, "at": now.isoformat(), "message": message},
            ]
            row.data = data
            row.status = status
            row.updated_at = now
            s.commit()


def reconcile_planning(node: str) -> None:
    for tenant in _tenant_ids():
        with tenant_scope(tenant), SessionLocal() as s:
            ids = list(
                s.scalars(
                    select(AITaskModel.id).where(
                        AITaskModel.tenant_id == tenant,
                        AITaskModel.node_id == node,
                        AITaskModel.status == "PLANNING",
                    )
                )
            )
        for task_id in ids:
            update_task(
                tenant,
                task_id,
                "ERROR",
                {},
                "节点重启，模型请求状态未知；不会自动重复请求和计费，请新建规划任务",
            )


def get_data_lease(tenant: str, run_id: str) -> dict[str, Any] | None:
    from .models import DataLeaseModel

    with tenant_scope(tenant), SessionLocal() as s:
        row = s.scalar(
            select(DataLeaseModel).where(
                DataLeaseModel.tenant_id == tenant, DataLeaseModel.run_id == run_id
            )
        )
        return (
            {"status": row.status, "data": row.data, "updated_at": row.updated_at} if row else None
        )
