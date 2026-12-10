import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from testos_contracts import AccessContext, AuditEvent, PrincipalKind
from testos_contracts.regression import IntegrationTokenInput

from .models import (
    IntegrationTokenModel,
    MembershipModel,
    RegressionExecutionModel,
    RegressionModel,
    TenantModel,
    UserModel,
)
from .repository import _audit_model
from .session import SessionLocal
from .tenancy import tenant_scope


def record(row: RegressionModel) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "created_by": row.created_by,
        "content": row.content,
        "baseline_run_id": row.baseline_run_id,
        "created_at": row.created_at.isoformat(),
    }


def execution(row: RegressionExecutionModel) -> dict[str, Any]:
    return {
        "run_id": row.run_id,
        "regression_id": row.regression_id,
        "request_id": row.request_id,
        "baseline_run_id": row.baseline_run_id,
        "build_ref": row.build_ref,
        "commit_sha": row.commit_sha,
        "submitted_by": row.submitted_by,
        "created_at": row.created_at.isoformat(),
    }


def get_regression(tenant: str, identifier: str) -> dict[str, Any] | None:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(RegressionModel, (tenant, identifier))
        return record(row) if row else None


def list_regressions(tenant: str) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as s:
        return [
            record(r)
            for r in s.scalars(
                select(RegressionModel)
                .where(RegressionModel.tenant_id == tenant)
                .order_by(RegressionModel.created_at.desc())
                .limit(500)
            )
        ]


def list_executions(tenant: str, identifier: str) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as s:
        return [
            execution(r)
            for r in s.scalars(
                select(RegressionExecutionModel)
                .where(
                    RegressionExecutionModel.tenant_id == tenant,
                    RegressionExecutionModel.regression_id == identifier,
                )
                .order_by(RegressionExecutionModel.created_at.desc())
                .limit(500)
            )
        ]


def token_record(row: IntegrationTokenModel) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "regression_ids": row.regression_ids,
        "allow_execute": row.allow_execute,
        "created_at": row.created_at.isoformat(),
        "expires_at": row.expires_at.isoformat(),
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
    }


def create_token(
    context: AccessContext, payload: IntegrationTokenInput, event: AuditEvent
) -> dict[str, Any]:
    now = datetime.now(UTC)
    identifier = uuid4().hex
    tenant_part = base64.urlsafe_b64encode(context.tenant_id.encode()).decode().rstrip("=")
    token = f"testos_it.{tenant_part}.{identifier}.{secrets.token_urlsafe(32)}"
    row = IntegrationTokenModel(
        tenant_id=context.tenant_id,
        id=identifier,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        name=payload.name,
        created_by=context.principal_id,
        regression_ids=sorted(set(payload.regression_ids)),
        allow_execute=payload.allow_execute,
        created_at=now,
        expires_at=now + timedelta(days=payload.expires_in_days),
    )
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        s.add(row)
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()
        return {**token_record(row), "token": token}


def list_tokens(tenant: str) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as s:
        return [
            token_record(r)
            for r in s.scalars(
                select(IntegrationTokenModel)
                .where(IntegrationTokenModel.tenant_id == tenant)
                .order_by(IntegrationTokenModel.created_at.desc())
            )
        ]


def revoke_token(tenant: str, identifier: str, event: AuditEvent) -> bool:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(IntegrationTokenModel, (tenant, identifier))
        if not row:
            return False
        row.revoked_at = datetime.now(UTC)
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()
        return True


def resolve_token(token: str) -> tuple[AccessContext, dict[str, Any]] | None:
    try:
        prefix, encoded, identifier, secret = token.split(".")
        if prefix != "testos_it" or len(token) > 1024:
            return None
        tenant = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        if not tenant or len(tenant) > 128:
            return None
    except (ValueError, UnicodeError):
        return None
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(IntegrationTokenModel, (tenant, identifier))
        if (
            not row
            or row.revoked_at
            or row.expires_at <= datetime.now(UTC)
            or not secrets.compare_digest(
                row.token_hash, hashlib.sha256(token.encode()).hexdigest()
            )
        ):
            return None
        tenant_row = s.get(TenantModel, tenant)
        issuer = s.scalar(
            select(MembershipModel).where(
                MembershipModel.tenant_id == tenant, MembershipModel.principal_id == row.created_by
            )
        )
        user = s.get(UserModel, issuer.user_id) if issuer else None
        if (
            not tenant_row
            or tenant_row.status != "ACTIVE"
            or not issuer
            or issuer.status != "ACTIVE"
            or not user
            or user.status != "ACTIVE"
            or not set(issuer.roles).intersection({"owner", "admin"})
        ):
            return None
        # This context never authenticates the general API: scoped endpoints check every regression.
        context = AccessContext(
            tenant_id=tenant,
            principal_id="integration-" + identifier,
            principal_kind=PrincipalKind.AGENT,
            roles=frozenset({"operator"}),
            authentication_mode="local",
        )
        return context, token_record(row)
