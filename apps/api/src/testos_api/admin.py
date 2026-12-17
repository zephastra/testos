import os
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from testos_contracts import (
    AccessContext,
    AccessDecision,
    AgentActionRequest,
    AuditEvent,
    LoginRequest,
    LoginResponse,
    MemberInput,
    MembershipUpdate,
    OIDCConfiguration,
    PasswordInput,
    Permission,
    PrincipalKind,
    ProjectInput,
    ResourceKind,
    ResourceRef,
    TenantStatus,
    WorkspaceInput,
)
from testos_contracts.project_index import ProjectEdit, ProjectSummary
from testos_policy import agent_request_hash, authorize
from testos_storage import (
    add_member,
    anchor_audit_head,
    append_audit_event,
    authenticate,
    create_approval,
    create_project,
    create_workspace,
    decide_approval,
    expire_approvals,
    list_approvals,
    list_members,
    list_projects,
    list_tenants,
    list_workspaces,
    remove_member,
    revoke_session,
    set_member_password,
    set_tenant_status,
    update_member,
    verify_audit_chain,
)
from testos_storage.project_index import publish_summary, summaries, update_project

from .dependencies import get_access_context

router = APIRouter()


def _authorize(context: AccessContext, permission: Permission, action: str) -> None:
    decision = authorize(context, permission)
    resource = ResourceRef(kind=ResourceKind.AUDIT_EVENT, id=action, tenant_id=context.tenant_id)
    append_audit_event(
        AuditEvent(
            event_id=str(uuid4()),
            tenant_id=context.tenant_id,
            actor_principal_id=context.principal_id,
            actor_kind=context.principal_kind,
            action=action,
            resource=resource,
            decision=decision.decision,
            reason=decision.reason,
        )
    )
    if decision.decision == AccessDecision.DENY:
        raise HTTPException(status_code=403, detail=decision.reason)


def _audit(context: AccessContext, action: str, metadata: dict[str, object]) -> None:
    append_audit_event(
        AuditEvent(
            event_id=str(uuid4()),
            tenant_id=context.tenant_id,
            actor_principal_id=context.principal_id,
            actor_kind=context.principal_kind,
            action=action,
            resource=ResourceRef(
                kind=ResourceKind.AUDIT_EVENT, id=str(uuid4()), tenant_id=context.tenant_id
            ),
            decision=AccessDecision.ALLOW,
            metadata=metadata,
        )
    )


@router.post("/auth/login", response_model=LoginResponse)
def login(request: LoginRequest) -> LoginResponse:
    try:
        return authenticate(request)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="invalid credentials") from exc


@router.post("/auth/logout", status_code=204)
def logout(context: AccessContext = Depends(get_access_context)) -> None:
    if context.session_id is None:
        raise HTTPException(status_code=400, detail="session is not revocable")
    revoke_session(context.session_id, context.tenant_id)
    _audit(context, "auth.logout", {"session_id": context.session_id})


@router.get("/auth/me")
def me(context: AccessContext = Depends(get_access_context)) -> dict[str, object]:
    return context.model_dump(mode="json")


@router.get("/auth/oidc", response_model=OIDCConfiguration)
def oidc_configuration() -> OIDCConfiguration:
    return OIDCConfiguration(
        configured=bool(os.getenv("TESTOS_OIDC_ISSUER")),
        issuer=os.getenv("TESTOS_OIDC_ISSUER"),
        client_id=os.getenv("TESTOS_OIDC_CLIENT_ID"),
    )


@router.get("/admin/members")
def members(context: AccessContext = Depends(get_access_context)) -> list[dict[str, object]]:
    _authorize(context, Permission.MEMBER_MANAGE, "member.list")
    return list_members(context.tenant_id)


@router.post("/admin/members", status_code=201)
def invite_member(
    request: MemberInput, context: AccessContext = Depends(get_access_context)
) -> dict[str, str]:
    _authorize(context, Permission.MEMBER_MANAGE, "member.invite")
    try:
        user_id = add_member(context.tenant_id, request)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(context, "member.invited", {"user_id": user_id, "roles": sorted(request.roles)})
    return {"user_id": user_id, "status": "PASSWORD_SETUP_REQUIRED"}


@router.post("/admin/members/{user_id}/password", status_code=204)
def set_password(
    user_id: str,
    request: PasswordInput,
    context: AccessContext = Depends(get_access_context),
) -> None:
    _authorize(context, Permission.MEMBER_MANAGE, "member.password_set")
    try:
        set_member_password(context.tenant_id, user_id, request.password)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="membership not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(context, "member.password_set", {"user_id": user_id})


@router.patch("/admin/members/{user_id}")
def patch_member(
    user_id: str,
    request: MembershipUpdate,
    context: AccessContext = Depends(get_access_context),
) -> dict[str, str]:
    _authorize(context, Permission.MEMBER_MANAGE, "member.update")
    try:
        update_member(context.tenant_id, user_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="membership not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(context, "member.updated", {"user_id": user_id})
    return {"user_id": user_id}


@router.delete("/admin/members/{user_id}", status_code=204)
def delete_member(user_id: str, context: AccessContext = Depends(get_access_context)) -> None:
    _authorize(context, Permission.MEMBER_MANAGE, "member.remove")
    try:
        remove_member(context.tenant_id, user_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="membership not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(context, "member.removed", {"user_id": user_id})


@router.get("/admin/tenants")
def tenants(context: AccessContext = Depends(get_access_context)) -> list[dict[str, object]]:
    _authorize(context, Permission.TENANT_MANAGE, "tenant.list")
    return [
        tenant.model_dump(mode="json")
        for tenant in list_tenants()
        if tenant.id == context.tenant_id
    ]


@router.patch("/admin/tenants/{tenant_id}")
def patch_tenant(
    tenant_id: str,
    status: TenantStatus,
    context: AccessContext = Depends(get_access_context),
) -> dict[str, str]:
    _authorize(context, Permission.TENANT_MANAGE, "tenant.update")
    if tenant_id != context.tenant_id:
        raise HTTPException(status_code=404, detail="tenant not found")
    if status == TenantStatus.SUSPENDED:
        raise HTTPException(status_code=409, detail="self-suspension requires a platform operator")
    try:
        set_tenant_status(tenant_id, status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="tenant not found") from exc
    _audit(context, "tenant.updated", {"tenant_id": tenant_id, "status": status.value})
    return {"tenant_id": tenant_id, "status": status.value}


@router.get("/workspaces")
def workspaces(context: AccessContext = Depends(get_access_context)) -> list[dict[str, object]]:
    return [item.model_dump(mode="json") for item in list_workspaces(context.tenant_id)]


@router.post("/workspaces", status_code=201)
def new_workspace(
    request: WorkspaceInput, context: AccessContext = Depends(get_access_context)
) -> dict[str, object]:
    _authorize(context, Permission.WORKSPACE_MANAGE, "workspace.create")
    try:
        workspace = create_workspace(context.tenant_id, request.id, request.name)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(context, "workspace.created", {"workspace_id": workspace.id})
    return workspace.model_dump(mode="json")


@router.get("/projects")
def projects(context: AccessContext = Depends(get_access_context)) -> list[dict[str, object]]:
    return [item.model_dump(mode="json") for item in list_projects(context.tenant_id)]


@router.post("/projects", status_code=201)
def new_project(
    request: ProjectInput, context: AccessContext = Depends(get_access_context)
) -> dict[str, object]:
    _authorize(context, Permission.WORKSPACE_MANAGE, "project.create")
    try:
        project = create_project(context.tenant_id, request.workspace_id, request.id, request.name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="workspace not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(context, "project.created", {"project_id": project.id})
    return project.model_dump(mode="json")


@router.patch("/projects/{project_id}")
def edit_project(
    project_id: str, request: ProjectEdit, context: AccessContext = Depends(get_access_context)
) -> dict[str, str]:
    _authorize(context, Permission.WORKSPACE_MANAGE, "project.update")
    try:
        update_project(context.tenant_id, project_id, request.name, request.status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="project not found") from exc
    _audit(context, "project.updated", {"project_id": project_id, "status": request.status})
    return {"id": project_id}


@router.post("/project-summaries")
def share_project_summary(
    request: ProjectSummary, context: AccessContext = Depends(get_access_context)
) -> dict[str, bool]:
    _authorize(context, Permission.RUN_SUBMIT, "project.summary.share")
    try:
        created = publish_summary(
            context.tenant_id, context.principal_id, request.model_dump(mode="json")
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="project not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(
        context,
        "project.summary.shared",
        {"project_id": request.project_id, "run_id": str(request.run_id)},
    )
    return {"created": created}


@router.get("/project-summaries")
def project_summaries(
    project_id: str, context: AccessContext = Depends(get_access_context)
) -> list[dict[str, object]]:
    _authorize(context, Permission.REPORT_READ, "project.summary.read")
    try:
        return summaries(context.tenant_id, project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="project not found") from exc


@router.get("/approvals")
def approvals(
    include_finished: bool = Query(default=False),
    context: AccessContext = Depends(get_access_context),
) -> list[dict[str, object]]:
    _authorize(context, Permission.APPROVAL_DECIDE, "approval.list")
    return [
        item.model_dump(mode="json") for item in list_approvals(context.tenant_id, include_finished)
    ]


@router.post("/approvals/requests", status_code=201)
def request_approval(
    request: AgentActionRequest, context: AccessContext = Depends(get_access_context)
) -> dict[str, object]:
    if context.principal_kind != PrincipalKind.AGENT:
        raise HTTPException(status_code=403, detail="only agent principals can request approval")
    if request.agent_principal_id != context.principal_id:
        raise HTTPException(status_code=403, detail="request principal mismatch")
    approval = create_approval(context.tenant_id, context.principal_id, agent_request_hash(request))
    _audit(
        context,
        "approval.requested",
        {"approval_id": approval.approval_id, "request_hash": approval.request_hash},
    )
    return approval.model_dump(mode="json")


@router.post("/approvals/{approval_id}/decision")
def approval_decision(
    approval_id: str,
    approve: bool = Query(...),
    reason: str = Query(default="", max_length=2048),
    context: AccessContext = Depends(get_access_context),
) -> dict[str, object]:
    _authorize(context, Permission.APPROVAL_DECIDE, "approval.decide")
    try:
        approval = decide_approval(
            context.tenant_id,
            approval_id,
            approver_principal_id=context.principal_id,
            approve=approve,
            reason=reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="approval not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(
        context,
        "approval.approved" if approve else "approval.rejected",
        {"approval_id": approval_id, "reason": reason},
    )
    return approval.model_dump(mode="json")


@router.post("/approvals/expire")
def expire(context: AccessContext = Depends(get_access_context)) -> dict[str, int]:
    _authorize(context, Permission.APPROVAL_DECIDE, "approval.expire")
    count = expire_approvals(context.tenant_id)
    return {"expired": count}


@router.post("/audit-events/verify")
def verify(context: AccessContext = Depends(get_access_context)) -> dict[str, object]:
    _authorize(context, Permission.AUDIT_VERIFY, "audit.verify")
    result = verify_audit_chain(context.tenant_id)
    _audit(context, "audit.verified", {"valid": bool(result["valid"])})
    return result


@router.post("/audit-events/anchor")
def anchor(
    external_reference: str | None = Query(default=None, max_length=2048),
    context: AccessContext = Depends(get_access_context),
) -> dict[str, object]:
    _authorize(context, Permission.AUDIT_VERIFY, "audit.anchor")
    try:
        result = anchor_audit_head(context.tenant_id, external_reference)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _audit(context, "audit.anchored", result)
    return result
