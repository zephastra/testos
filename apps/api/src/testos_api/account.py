from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from testos_contracts import AccessContext, AuditEvent, PrincipalKind, ResourceKind
from testos_storage.account import (
    change_own_password,
    own_profile,
    revoke_other_sessions,
    update_own_profile,
)

from .dependencies import get_access_context
from .driver_routes import _event

router = APIRouter(prefix="/account")


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=1, max_length=256)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


def _human(context: AccessContext) -> None:
    if context.principal_kind != PrincipalKind.HUMAN or not context.user_id:
        raise HTTPException(status_code=403, detail="需要真实用户登录")


@router.get("")
def profile(context: Annotated[AccessContext, Depends(get_access_context)]) -> Any:
    _human(context)
    try:
        return own_profile(context)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("")
def update(
    payload: ProfileUpdate, context: Annotated[AccessContext, Depends(get_access_context)]
) -> Any:
    _human(context)
    if not payload.display_name.strip():
        raise HTTPException(status_code=422, detail="显示名称不能为空")
    update_own_profile(
        context, payload.display_name, _account_event(context, "account", "account.updated")
    )
    return own_profile(context)


@router.post("/password")
def password(
    payload: PasswordChange, context: Annotated[AccessContext, Depends(get_access_context)]
) -> Any:
    _human(context)
    try:
        change_own_password(
            context,
            payload.current_password,
            payload.new_password,
            _account_event(context, "account", "account.password_changed"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"reauthenticate": True}


@router.post("/sessions/revoke-others")
def revoke(context: Annotated[AccessContext, Depends(get_access_context)]) -> Any:
    _human(context)
    revoke_other_sessions(context, _account_event(context, "account", "account.sessions_revoked"))
    return {"status": "revoked"}


def _account_event(context: AccessContext, resource: str, action: str) -> AuditEvent:
    event = _event(context, resource, action)
    return event.model_copy(
        update={
            "resource": event.resource.model_copy(
                update={"kind": ResourceKind.USER, "id": context.user_id or context.principal_id}
            )
        }
    )
