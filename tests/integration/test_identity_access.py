import os
from uuid import uuid4

import pytest

from testos_contracts import LoginRequest, MemberInput, PrincipalStatus
from testos_storage import (
    add_member,
    authenticate,
    context_from_token,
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
