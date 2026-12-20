from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from uuid import uuid4

from sqlalchemy import delete, or_, select, text
from sqlalchemy.exc import IntegrityError
from testos_contracts import (
    AccessContext,
    LoginRequest,
    LoginResponse,
    MemberInput,
    MembershipUpdate,
    PrincipalKind,
    PrincipalStatus,
    Project,
    Role,
    TenantMembership,
    TenantRecord,
    TenantStatus,
    UserIdentity,
    Workspace,
)

from .models import (
    MembershipModel,
    ProjectModel,
    SessionModel,
    TenantModel,
    UserModel,
    WorkspaceModel,
)
from .repository import list_object_grants
from .security import create_session_token, dummy_password_verify, hash_password, verify_password
from .session import SessionLocal
from .tenancy import tenant_scope


def _user_record(model: UserModel) -> UserIdentity:
    return UserIdentity(
        id=model.id,
        email=model.email,
        display_name=model.display_name,
        provider=cast(Literal["local", "oidc"], model.provider),
        subject=model.subject,
        status=PrincipalStatus(model.status),
        created_at=model.created_at,
    )


def _membership_record(model: MembershipModel) -> TenantMembership:
    return TenantMembership(
        tenant_id=model.tenant_id,
        user_id=model.user_id,
        principal_id=model.principal_id,
        roles=frozenset(cast(list[Role], model.roles)),
        status=PrincipalStatus(model.status),
    )


def ensure_default_tenant() -> None:
    with tenant_scope("default"), SessionLocal() as session:
        if session.get(TenantModel, "default") is None:
            session.add(TenantModel(id="default", name="Default Tenant", status="ACTIVE"))
            session.commit()


def bootstrap_owner(email: str, display_name: str, password: str) -> str:
    """Create the first local owner. Existing accounts are never overwritten."""
    ensure_default_tenant()
    normalized = email.strip().lower()
    with tenant_scope("default"), SessionLocal() as session:
        existing = session.scalar(select(UserModel).where(UserModel.email == normalized))
        if existing is not None:
            raise ValueError("a user with this email already exists")
        user_id = str(uuid4())
        principal_id = f"user:{user_id}"
        session.add(
            UserModel(
                id=user_id,
                email=normalized,
                display_name=display_name,
                provider="local",
                subject=normalized,
                password_hash=hash_password(password),
            )
        )
        session.flush()
        session.add(
            MembershipModel(
                tenant_id="default",
                user_id=user_id,
                principal_id=principal_id,
                roles=["owner"],
            )
        )
        session.commit()
        return user_id


def authenticate(request: LoginRequest) -> LoginResponse:
    now = datetime.now(UTC)
    with tenant_scope(request.tenant_id), SessionLocal() as session:
        user = session.scalar(
            select(UserModel).where(
                UserModel.email == request.email.strip().lower(),
                UserModel.provider == "local",
            )
        )
        if user is None or user.password_hash is None:
            dummy_password_verify(request.password)
            raise ValueError("invalid credentials")
        if not verify_password(request.password, user.password_hash):
            raise ValueError("invalid credentials")
        if user.status != PrincipalStatus.ACTIVE.value:
            raise ValueError("account is disabled")
        tenant = session.get(TenantModel, request.tenant_id)
        membership = session.scalar(
            select(MembershipModel).where(
                MembershipModel.tenant_id == request.tenant_id,
                MembershipModel.user_id == user.id,
            )
        )
        if (
            tenant is None
            or tenant.status != TenantStatus.ACTIVE.value
            or membership is None
            or membership.status != PrincipalStatus.ACTIVE.value
        ):
            raise ValueError("invalid credentials")
        token, token_hash = create_session_token()
        expires_at = now + timedelta(hours=8)
        session.add(
            SessionModel(
                id=str(uuid4()),
                token_hash=token_hash,
                user_id=user.id,
                tenant_id=request.tenant_id,
                principal_id=membership.principal_id,
                expires_at=expires_at,
            )
        )
        session.commit()
        return LoginResponse(
            access_token=token,
            expires_at=expires_at,
            tenant_id=request.tenant_id,
            principal_id=membership.principal_id,
            display_name=user.display_name,
            roles=frozenset(cast(list[Role], membership.roles)),
        )


def context_from_token(token: str) -> AccessContext | None:
    from .security import hash_token

    with tenant_scope("__auth_lookup__"), SessionLocal() as session:
        session_model = session.scalar(
            select(SessionModel).where(SessionModel.token_hash == hash_token(token))
        )
        if session_model is None or session_model.revoked_at is not None:
            return None
        now = datetime.now(UTC)
        if session_model.expires_at <= now:
            return None
        # Use the token's tenant for RLS before resolving user and membership.
        session.execute(
            text("SELECT set_config('testos.tenant_id', :tenant_id, true)"),
            {"tenant_id": session_model.tenant_id},
        )
        user = session.get(UserModel, session_model.user_id)
        tenant = session.get(TenantModel, session_model.tenant_id)
        membership = session.scalar(
            select(MembershipModel).where(
                MembershipModel.tenant_id == session_model.tenant_id,
                MembershipModel.user_id == session_model.user_id,
                MembershipModel.principal_id == session_model.principal_id,
            )
        )
        if user is None or tenant is None or membership is None:
            return None
        if (
            user.status != PrincipalStatus.ACTIVE.value
            or tenant.status != TenantStatus.ACTIVE.value
            or membership.status != PrincipalStatus.ACTIVE.value
        ):
            return None
        with tenant_scope(tenant.id):
            grants = list_object_grants(tenant.id, membership.principal_id)
        return AccessContext(
            tenant_id=tenant.id,
            principal_id=membership.principal_id,
            principal_kind=PrincipalKind.HUMAN,
            tenant_status=TenantStatus(tenant.status),
            principal_status=PrincipalStatus(membership.status),
            roles=frozenset(cast(list[Role], membership.roles)),
            object_grants=frozenset(grants),
            authentication_mode="local",
            user_id=user.id,
            session_id=session_model.id,
        )


def revoke_session(session_id: str, tenant_id: str) -> None:
    now = datetime.now(UTC)
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(SessionModel).where(
                SessionModel.id == session_id, SessionModel.tenant_id == tenant_id
            )
        )
        if model is not None:
            model.revoked_at = now
            session.commit()


def list_members(tenant_id: str) -> list[dict[str, object]]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        rows = session.execute(
            select(MembershipModel, UserModel)
            .join(UserModel, UserModel.id == MembershipModel.user_id)
            .where(MembershipModel.tenant_id == tenant_id)
            .order_by(MembershipModel.principal_id)
        ).all()
        return [
            {
                "membership": _membership_record(membership).model_dump(mode="json"),
                "user": _user_record(user).model_dump(mode="json"),
            }
            for membership, user in rows
        ]


def add_member(tenant_id: str, request: MemberInput) -> str:
    email = request.email.strip().lower()
    with tenant_scope(tenant_id), SessionLocal() as session:
        user = session.scalar(select(UserModel).where(UserModel.email == email))
        if user is None:
            user = UserModel(
                id=str(uuid4()),
                email=email,
                display_name=request.display_name,
                provider="local",
                subject=email,
                password_hash=None,
            )
            session.add(user)
            session.flush()
        if user.provider != "local":
            raise ValueError("only local identities can be invited in this mode")
        session.add(
            MembershipModel(
                tenant_id=tenant_id,
                user_id=user.id,
                principal_id=f"user:{user.id}",
                roles=sorted(request.roles),
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ValueError("user is already a member of this tenant") from exc
        return user.id


def set_member_password(tenant_id: str, user_id: str, password: str) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        membership = session.scalar(
            select(MembershipModel).where(
                MembershipModel.tenant_id == tenant_id, MembershipModel.user_id == user_id
            )
        )
        if membership is None:
            raise KeyError("membership not found")
        user = session.get(UserModel, user_id)
        if user is None or user.provider != "local":
            raise ValueError("local user not found")
        user.password_hash = hash_password(password)
        session.execute(
            delete(SessionModel).where(
                SessionModel.tenant_id == tenant_id, SessionModel.user_id == user_id
            )
        )
        session.commit()


def update_member(tenant_id: str, user_id: str, request: MembershipUpdate) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        membership = session.scalar(
            select(MembershipModel).where(
                MembershipModel.tenant_id == tenant_id, MembershipModel.user_id == user_id
            )
        )
        if membership is None:
            raise KeyError("membership not found")
        if request.roles is not None:
            if "owner" in membership.roles:
                raise ValueError("ownership transfer is not enabled in this prototype")
            if "owner" in request.roles:
                raise ValueError("only the bootstrap owner can hold ownership")
            membership.roles = sorted(request.roles)
        if request.status is not None:
            if "owner" in membership.roles and request.status != PrincipalStatus.ACTIVE:
                raise ValueError("the owner cannot be disabled")
            membership.status = request.status.value
            if request.status == PrincipalStatus.DISABLED:
                session.execute(
                    delete(SessionModel).where(
                        SessionModel.tenant_id == tenant_id,
                        SessionModel.principal_id == membership.principal_id,
                    )
                )
        session.commit()


def remove_member(tenant_id: str, user_id: str) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        membership = session.scalar(
            select(MembershipModel).where(
                MembershipModel.tenant_id == tenant_id, MembershipModel.user_id == user_id
            )
        )
        if membership is None:
            raise KeyError("membership not found")
        if "owner" in membership.roles:
            raise ValueError("the owner cannot be removed")
        session.delete(membership)
        session.execute(
            delete(SessionModel).where(
                SessionModel.tenant_id == tenant_id,
                SessionModel.principal_id == membership.principal_id,
            )
        )
        session.commit()


def list_tenants() -> list[TenantRecord]:
    with tenant_scope("__auth_lookup__"), SessionLocal() as session:
        return [
            TenantRecord(id=model.id, name=model.name, status=TenantStatus(model.status))
            for model in session.scalars(select(TenantModel).order_by(TenantModel.id)).all()
        ]


def set_tenant_status(tenant_id: str, status: TenantStatus) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(TenantModel, tenant_id)
        if model is None:
            raise KeyError("tenant not found")
        model.status = status.value
        session.commit()


def list_workspaces(tenant_id: str) -> list[Workspace]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        return [
            Workspace(
                id=model.id,
                tenant_id=model.tenant_id,
                name=model.name,
                status=TenantStatus(model.status),
                created_at=model.created_at,
            )
            for model in session.scalars(
                select(WorkspaceModel)
                .where(WorkspaceModel.tenant_id == tenant_id)
                .order_by(WorkspaceModel.id)
            ).all()
        ]


def create_workspace(tenant_id: str, workspace_id: str, name: str) -> Workspace:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = WorkspaceModel(id=workspace_id, tenant_id=tenant_id, name=name)
        session.add(model)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ValueError("workspace already exists in tenant") from exc
        return Workspace(
            id=model.id,
            tenant_id=model.tenant_id,
            name=model.name,
            status=TenantStatus(model.status),
            created_at=model.created_at,
        )


def list_projects(tenant_id: str) -> list[Project]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        return [
            Project(
                id=model.id,
                tenant_id=model.tenant_id,
                workspace_id=model.workspace_id,
                name=model.name,
                status=TenantStatus(model.status),
                created_at=model.created_at,
            )
            for model in session.scalars(
                select(ProjectModel)
                .where(ProjectModel.tenant_id == tenant_id)
                .order_by(ProjectModel.id)
            ).all()
        ]


def create_project(tenant_id: str, workspace_id: str, project_id: str, name: str) -> Project:
    with tenant_scope(tenant_id), SessionLocal() as session:
        workspace = session.get(WorkspaceModel, {"id": workspace_id, "tenant_id": tenant_id})
        if workspace is None:
            raise KeyError("workspace not found")
        model = ProjectModel(
            id=project_id, tenant_id=tenant_id, workspace_id=workspace_id, name=name
        )
        session.add(model)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ValueError("project already exists in tenant") from exc
        return Project(
            id=model.id,
            tenant_id=model.tenant_id,
            workspace_id=model.workspace_id,
            name=model.name,
            status=TenantStatus(model.status),
            created_at=model.created_at,
        )


def find_user_ids(tenant_id: str, query: str) -> list[str]:
    pattern = f"%{query.lower()}%"
    with tenant_scope(tenant_id), SessionLocal() as session:
        return list(
            session.scalars(
                select(UserModel.id)
                .join(MembershipModel, MembershipModel.user_id == UserModel.id)
                .where(
                    MembershipModel.tenant_id == tenant_id,
                    or_(UserModel.email.ilike(pattern), UserModel.display_name.ilike(pattern)),
                )
                .order_by(UserModel.id)
            ).all()
        )
