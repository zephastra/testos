import os
from uuid import uuid4

import pytest
from testos_contracts import LoginRequest, MemberInput, PrincipalStatus
from testos_storage import (
    add_member,
    authenticate,
    context_from_token,
    create_project,
    create_workspace,
    list_projects,
    revoke_session,
    set_member_password,
)
from testos_storage.models import TenantModel
from testos_storage.session import SessionLocal

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL"),
    reason="set TESTOS_DATABASE_URL to run PostgreSQL integration tests",
)


def test_local_member_login_and_session_revocation() -> None:
    tenant_id = f"identity-tenant-{uuid4()}"
    email = f"user-{uuid4()}@example.com"
    password = "a-long-test-password"
    with SessionLocal() as session:
        session.add(TenantModel(id=tenant_id, name="Identity Test", status="ACTIVE"))
        session.commit()
    user_id = add_member(
        tenant_id,
        MemberInput(email=email, display_name="Test User", roles=["viewer"]),
    )
    set_member_password(tenant_id, user_id, password)
    login = authenticate(LoginRequest(email=email, password=password, tenant_id=tenant_id))
    context = context_from_token(login.access_token)
    assert context is not None
    assert context.tenant_id == tenant_id
    assert context.roles == frozenset({"viewer"})
    assert context.principal_status == PrincipalStatus.ACTIVE
    assert context.session_id is not None
    revoke_session(context.session_id, tenant_id)
    assert context_from_token(login.access_token) is None


def test_project_uses_selected_workspace_in_current_tenant() -> None:
    tenant, other = (f"tenant-{uuid4()}" for _ in range(2))
    with SessionLocal() as session:
        for identifier in (tenant, other):
            session.add(TenantModel(id=identifier, name="Workspace Test", status="ACTIVE"))
        session.commit()

    workspace = create_workspace(tenant, f"ws-{uuid4()}", "Engineering")
    project_id = f"project-{uuid4()}"
    with pytest.raises(KeyError, match="workspace not found"):
        create_project(other, workspace.id, project_id, "Unavailable")
    assert list_projects(other) == []
    project = create_project(tenant, workspace.id, project_id, "Checkout")
    assert project.workspace_id == workspace.id
    assert project.tenant_id == tenant
    assert [p.id for p in list_projects(tenant)] == [project_id]
