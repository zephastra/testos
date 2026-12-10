from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from testos_contracts import AccessContext, AuditEvent

from .models import MembershipModel, SessionModel, UserModel
from .repository import _audit_model
from .security import hash_password, verify_password
from .session import SessionLocal
from .tenancy import tenant_scope


def own_profile(context: AccessContext) -> dict[str, Any]:
    if not context.user_id:
        raise ValueError("此登录方式没有本地用户资料")
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        user = s.get(UserModel, context.user_id)
        membership = s.get(MembershipModel, (context.tenant_id, context.user_id))
        if not user or not membership or membership.principal_id != context.principal_id:
            raise ValueError("用户不存在")
        now = datetime.now(UTC)
        sessions = s.scalars(
            select(SessionModel).where(
                SessionModel.user_id == user.id,
                SessionModel.tenant_id == context.tenant_id,
                SessionModel.revoked_at.is_(None),
                SessionModel.expires_at > now,
            )
        ).all()
        return {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "provider": user.provider,
            "created_at": user.created_at,
            "tenant_id": context.tenant_id,
            "roles": sorted(context.roles),
            "sessions": [
                {
                    "id": m.id,
                    "current": m.id == context.session_id,
                    "created_at": m.created_at,
                    "expires_at": m.expires_at,
                }
                for m in sessions
            ],
        }


def update_own_profile(context: AccessContext, display_name: str, event: AuditEvent) -> None:
    own_profile(context)
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        user = s.get(UserModel, context.user_id)
        assert user is not None
        user.display_name = display_name.strip()
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()


def change_own_password(context: AccessContext, current: str, new: str, event: AuditEvent) -> None:
    own_profile(context)
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        user = s.scalar(select(UserModel).where(UserModel.id == context.user_id).with_for_update())
        if (
            not user
            or user.provider != "local"
            or not user.password_hash
            or not verify_password(current, user.password_hash)
        ):
            raise ValueError("当前密码不正确，或账号由外部身份服务管理")
        if verify_password(new, user.password_hash):
            raise ValueError("新密码不能与当前密码相同")
        user.password_hash = hash_password(new)
        s.execute(
            update(SessionModel)
            .where(SessionModel.user_id == user.id)
            .values(revoked_at=datetime.now(UTC))
        )
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()


def revoke_other_sessions(context: AccessContext, event: AuditEvent) -> None:
    own_profile(context)
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        s.execute(
            update(SessionModel)
            .where(
                SessionModel.user_id == context.user_id,
                SessionModel.tenant_id == context.tenant_id,
                SessionModel.id != context.session_id,
            )
            .values(revoked_at=datetime.now(UTC))
        )
        audit, _ = _audit_model(s, event)
        s.add(audit)
        s.commit()
