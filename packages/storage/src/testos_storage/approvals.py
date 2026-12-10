from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from testos_contracts import (
    ApprovalStatus,
    HumanApproval,
    PrincipalKind,
)
from testos_policy import consume_agent_approval

from .models import ApprovalModel
from .session import SessionLocal
from .tenancy import tenant_scope


def _record(model: ApprovalModel) -> HumanApproval:
    return HumanApproval.model_validate(
        {
            "approval_id": model.approval_id,
            "request_hash": model.request_hash,
            "tenant_id": model.tenant_id,
            "requester_principal_id": model.requester_principal_id,
            "requested_at": model.requested_at,
            "expires_at": model.expires_at,
            "status": model.status,
            "approved_by": model.approved_by,
            "approver_kind": model.approver_kind,
            "approved_at": model.approved_at,
            "consumed_at": model.consumed_at,
            "reason": model.reason,
        }
    )


def create_approval(
    tenant_id: str, requester_principal_id: str, request_hash: str, expires_in_seconds: int = 900
) -> HumanApproval:
    if not 60 <= expires_in_seconds <= 3600:
        raise ValueError("approval lifetime must be between 60 and 3600 seconds")
    now = datetime.now(timezone.utc)
    model = ApprovalModel(
        approval_id=str(uuid4()),
        request_hash=request_hash,
        tenant_id=tenant_id,
        requester_principal_id=requester_principal_id,
        requested_at=now,
        expires_at=now + timedelta(seconds=expires_in_seconds),
        status=ApprovalStatus.PENDING.value,
        reason="",
    )
    with tenant_scope(tenant_id), SessionLocal() as session:
        session.add(model)
        session.commit()
        session.refresh(model)
        return _record(model)


def get_approval(tenant_id: str, approval_id: str) -> HumanApproval | None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(ApprovalModel, (tenant_id, approval_id))
        return _record(model) if model else None


def list_approvals(tenant_id: str, include_finished: bool = False) -> list[HumanApproval]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        statement = select(ApprovalModel).where(ApprovalModel.tenant_id == tenant_id)
        if not include_finished:
            statement = statement.where(ApprovalModel.status == ApprovalStatus.PENDING.value)
        return [
            _record(model)
            for model in session.scalars(
                statement.order_by(ApprovalModel.requested_at.desc())
            ).all()
        ]


def decide_approval(
    tenant_id: str,
    approval_id: str,
    *,
    approver_principal_id: str,
    approve: bool,
    reason: str,
) -> HumanApproval:
    now = datetime.now(timezone.utc)
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(ApprovalModel)
            .where(
                ApprovalModel.tenant_id == tenant_id,
                ApprovalModel.approval_id == approval_id,
            )
            .with_for_update()
        )
        if model is None:
            raise KeyError("approval not found")
        if model.status != ApprovalStatus.PENDING.value:
            raise ValueError("only pending approvals can be decided")
        if model.expires_at <= now:
            model.status = ApprovalStatus.EXPIRED.value
            session.commit()
            raise ValueError("approval has expired")
        if model.requester_principal_id == approver_principal_id:
            raise ValueError("requester cannot approve their own action")
        model.status = (
            ApprovalStatus.APPROVED.value if approve else ApprovalStatus.REJECTED.value
        )
        model.approved_by = approver_principal_id
        model.approver_kind = PrincipalKind.HUMAN.value
        model.approved_at = now
        model.reason = reason
        session.commit()
        session.refresh(model)
        return _record(model)


def consume_approval(tenant_id: str, approval: HumanApproval) -> HumanApproval:
    consumed = consume_agent_approval(approval)
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(ApprovalModel)
            .where(
                ApprovalModel.tenant_id == tenant_id,
                ApprovalModel.approval_id == approval.approval_id,
            )
            .with_for_update()
        )
        if model is None or model.status != ApprovalStatus.APPROVED.value:
            raise ValueError("approval is no longer approved")
        if model.expires_at <= datetime.now(timezone.utc):
            model.status = ApprovalStatus.EXPIRED.value
            session.commit()
            raise ValueError("approval has expired")
        model.status = ApprovalStatus.CONSUMED.value
        model.consumed_at = consumed.consumed_at
        session.commit()
        session.refresh(model)
        return _record(model)


def expire_approvals(tenant_id: str) -> int:
    now = datetime.now(timezone.utc)
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = list(
            session.scalars(
                select(ApprovalModel).where(
                    ApprovalModel.tenant_id == tenant_id,
                    ApprovalModel.status == ApprovalStatus.PENDING.value,
                    ApprovalModel.expires_at <= now,
                )
            ).all()
        )
        for model in models:
            model.status = ApprovalStatus.EXPIRED.value
        session.commit()
        return len(models)
