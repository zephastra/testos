import os
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

from cryptography.fernet import Fernet
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from testos_contracts import AuditEvent
from testos_contracts.ai import AIProviderInput, AITaskInput

from .models import AIProviderModel, AITaskModel, AuditEventModel
from .repository import _audit_model, _tenant_ids
from .session import SessionLocal
from .tenancy import tenant_scope


def cipher() -> Fernet:
    key = os.getenv("TESTOS_SECRET_KEY")
    if not key:
        raise ValueError("服务器未配置 TESTOS_SECRET_KEY，无法安全保存模型密钥")
    return Fernet(key.encode())


def _provider_state(row: AIProviderModel | None) -> dict[str, Any]:
    if row is None:
        return {"active_id": None, "connections": {}, "max_daily_plans": 20}
    config = row.configuration
    if "connections" in config:
        return {**config, "connections": dict(config["connections"])}
    return {
        "active_id": "default",
        "connections": {"default": {**config, "name": config["model"]}},
        "max_daily_plans": config.get("max_daily_plans", 20),
    }


def _provider_view(
    state: dict[str, Any], row: AIProviderModel | None, identifier: str
) -> dict[str, Any]:
    profile = state["connections"][identifier]
    secret = row.encrypted_key if row and identifier == "default" else profile.get("encrypted")
    fields = ("name", "model", "base_url", "revision", "max_output_tokens")
    return {
        **{field: profile[field] for field in fields},
        "id": identifier,
        "is_default": identifier == state["active_id"],
        "has_key": bool(secret),
    }


def list_providers(tenant: str) -> dict[str, Any]:
    with tenant_scope(tenant), SessionLocal() as session:
        row = session.get(AIProviderModel, tenant)
        state = _provider_state(row)
        return {
            "connections": [
                _provider_view(state, row, identifier)
                for identifier in state["connections"]
            ],
            "encryption_ready": bool(os.getenv("TESTOS_SECRET_KEY")),
            "max_daily_plans": state["max_daily_plans"],
        }


def _lock_providers(session: Session, tenant: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "ai-provider:" + tenant}
    )


def save_provider(
    tenant: str, payload: AIProviderInput, event: AuditEvent, identifier: str | None = None
) -> dict[str, Any]:
    encryption = cipher()
    with tenant_scope(tenant), SessionLocal() as session:
        _lock_providers(session, tenant)
        row = session.get(AIProviderModel, tenant)
        state = _provider_state(row)
        identifier = identifier or state["active_id"] or "default"
        profiles = state["connections"]
        old = profiles.get(identifier, {})
        encrypted = row.encrypted_key if row and identifier == "default" else old.get("encrypted")
        if payload.clear_key:
            encrypted = None
        if payload.api_key:
            encrypted = encryption.encrypt(payload.api_key.encode()).decode()
        elif encrypted and old and (
            urlsplit(old["base_url"]).netloc.lower() != urlsplit(payload.base_url).netloc.lower()
            or urlsplit(old["base_url"]).scheme != urlsplit(payload.base_url).scheme
        ):
            raise ValueError("切换服务地址时，请提供新密钥或明确清除旧密钥。")
        if len(profiles) >= 20 and identifier not in profiles:
            raise ValueError("每个空间最多保存 20 条模型连接。")
        profiles[identifier] = {
            "name": payload.name or old.get("name") or payload.model,
            "base_url": payload.base_url.rstrip("/"),
            "model": payload.model,
            "max_output_tokens": payload.max_output_tokens,
            "revision": uuid4().hex,
        }
        if identifier != "default":
            profiles[identifier]["encrypted"] = encrypted
        state["active_id"] = state["active_id"] or identifier
        state["max_daily_plans"] = payload.max_daily_plans
        if row is None:
            row = AIProviderModel(tenant_id=tenant)
            session.add(row)
        row.configuration = state
        if identifier == "default":
            row.encrypted_key = encrypted
        audit, _ = _audit_model(session, event)
        session.add(audit)
        session.commit()
    return provider_info(tenant)


def change_provider(
    tenant: str, identifier: str, event: AuditEvent, *, remove: bool
) -> None:
    with tenant_scope(tenant), SessionLocal() as session:
        _lock_providers(session, tenant)
        row = session.get(AIProviderModel, tenant)
        state = _provider_state(row)
        profiles = state["connections"]
        if row is None or identifier not in profiles:
            raise ValueError("该模型连接不存在。")
        if remove:
            if state["active_id"] == identifier and len(profiles) > 1:
                raise ValueError("请先选择另一条默认连接，再删除当前默认连接。")
            del profiles[identifier]
            if state["active_id"] == identifier:
                state["active_id"] = None
            if identifier == "default":
                row.encrypted_key = None
        else:
            state["active_id"] = identifier
        row.configuration = state
        audit, _ = _audit_model(session, event)
        session.add(audit)
        session.commit()


def provider_info(tenant: str) -> dict[str, Any]:
    result = list_providers(tenant)
    active = next((profile for profile in result["connections"] if profile["is_default"]), None)
    return {
        "configured": bool(active),
        "has_key": False,
        "max_daily_plans": result["max_daily_plans"],
        "encryption_ready": result["encryption_ready"],
        **(active or {}),
    }


def provider_credentials(
    tenant: str, identifier: str | None = None
) -> tuple[dict[str, Any], str | None]:
    with tenant_scope(tenant), SessionLocal() as session:
        row = session.get(AIProviderModel, tenant)
        state = _provider_state(row)
        identifier = identifier or state["active_id"]
        if row is None or identifier not in state["connections"]:
            raise ValueError("尚未配置模型服务，请由管理员在 AI 设置中接入")
        profile = state["connections"][identifier]
        encrypted = row.encrypted_key if identifier == "default" else profile.get("encrypted")
        return _provider_view(state, row, identifier) | {
            "max_daily_plans": state["max_daily_plans"]
        }, cipher().decrypt(encrypted.encode()).decode() if encrypted else None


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


def _lock_ai_budget(session: Session, tenant: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "ai-budget:" + tenant}
    )


def _check_ai_budget(session: Session, tenant: str, provider: dict[str, Any]) -> None:
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    plans = session.scalar(
        select(func.count())
        .select_from(AITaskModel)
        .where(AITaskModel.tenant_id == tenant, AITaskModel.created_at > cutoff)
    ) or 0
    diagnoses = session.scalar(
        select(func.count())
        .select_from(AuditEventModel)
        .where(
            AuditEventModel.tenant_id == tenant,
            AuditEventModel.action == "ai.diagnosis_requested",
            AuditEventModel.occurred_at > cutoff,
        )
    ) or 0
    if plans + diagnoses >= provider.get("max_daily_plans", 20):
        raise ValueError("已达到当前空间滚动 24 小时的 AI 规划和诊断共享上限")


def reserve_diagnosis(provider: dict[str, Any], event: AuditEvent) -> None:
    tenant = event.tenant_id
    with tenant_scope(tenant), SessionLocal() as session:
        _lock_ai_budget(session, tenant)
        _check_ai_budget(session, tenant, provider)
        audit, _ = _audit_model(session, event)
        session.add(audit)
        session.commit()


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
        _lock_ai_budget(s, tenant)
        existing = s.get(AITaskModel, task_id)
        if existing:
            if (
                existing.tenant_id != tenant
                or existing.principal_id != principal
                or existing.data["request"] != request.model_dump(mode="json")
            ):
                raise ValueError("规划请求标识已用于不同内容")
            return _record(existing)
        _check_ai_budget(s, tenant, provider)
        row = AITaskModel(
            id=task_id,
            tenant_id=tenant,
            principal_id=principal,
            node_id=node,
            status="QUEUED",
            data={
                "request": request.model_dump(mode="json"),
                "provider_revision": provider["revision"],
                "provider_id": provider.get("id", "default"),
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
