from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from testos_contracts import AccessContext, AuditEvent, Permission, ResourceKind, ResourceRef
from testos_contracts.regression import IntegrationTokenInput, RegressionExecute
from testos_storage.regressions import (
    create_token,
    get_regression,
    list_tokens,
    resolve_token,
    revoke_token,
)

from .dependencies import get_access_context
from .regression_routes import (
    SeriesInput,
    _load_regression,
    execute_regression,
    performance_comparison,
    regression,
    regression_result,
)
from .routes import _authorize, _scenario_audit

router = APIRouter()
Context = Annotated[AccessContext, Depends(get_access_context)]


def _admin(context: AccessContext) -> None:
    _authorize(
        context,
        Permission.ACCESS_MANAGE,
        ResourceRef(
            kind=ResourceKind.INTEGRATION_TOKEN, id="collection", tenant_id=context.tenant_id
        ),
        "integration.manage",
    )


def _event(context: AccessContext, action: str, identifier: str = "collection") -> AuditEvent:
    return _scenario_audit(
        context,
        ResourceRef(
            kind=ResourceKind.INTEGRATION_TOKEN, id=identifier, tenant_id=context.tenant_id
        ),
        action,
        "scoped integration credentials",
    )


@router.get("/integration-tokens")
def tokens(context: Context) -> list[dict[str, Any]]:
    _admin(context)
    return list_tokens(context.tenant_id)


@router.post("/integration-tokens")
def new_token(payload: IntegrationTokenInput, context: Context) -> dict[str, Any]:
    _admin(context)
    for identifier in payload.regression_ids:
        _load_regression(identifier, context)
    return create_token(context, payload, _event(context, "integration.token_created"))


@router.delete("/integration-tokens/{identifier}", status_code=204)
def delete_token(identifier: str, context: Context) -> None:
    _admin(context)
    if not revoke_token(
        context.tenant_id, identifier, _event(context, "integration.token_revoked", identifier)
    ):
        raise HTTPException(status_code=404, detail="Integration token not found")


def machine(
    authorization: Annotated[str | None, Header()] = None,
) -> tuple[AccessContext, dict[str, Any]]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Integration token required")
    value = resolve_token(authorization[7:].strip())
    if not value:
        raise HTTPException(status_code=401, detail="Invalid, expired or revoked integration token")
    return value


Machine = Annotated[tuple[AccessContext, dict[str, Any]], Depends(machine)]


def scope(
    credentials: tuple[AccessContext, dict[str, Any]], identifier: str, write: bool = False
) -> AccessContext:
    context, token = credentials
    if identifier not in token["regression_ids"] or (write and not token["allow_execute"]):
        raise HTTPException(
            status_code=403, detail="Token does not permit this regression operation"
        )
    return context


@router.get("/integrations/v1/regressions")
def machine_regressions(credentials: Machine) -> list[dict[str, Any]]:
    context, token = credentials
    return [
        row
        for identifier in token["regression_ids"]
        if (row := get_regression(context.tenant_id, identifier))
    ]


@router.get("/integrations/v1/regressions/{identifier}")
def machine_regression(identifier: str, credentials: Machine) -> dict[str, Any]:
    return regression(identifier, scope(credentials, identifier))


@router.post("/integrations/v1/regressions/{identifier}/execute")
def machine_execute(
    identifier: str, payload: RegressionExecute, credentials: Machine
) -> dict[str, Any]:
    return execute_regression(identifier, payload, scope(credentials, identifier, True))


@router.get("/integrations/v1/regressions/{identifier}/runs/{run_id}/result")
def machine_result(identifier: str, run_id: str, credentials: Machine) -> dict[str, Any]:
    return regression_result(identifier, run_id, scope(credentials, identifier))


@router.post("/integrations/v1/regressions/{identifier}/performance-comparison")
def machine_series(identifier: str, payload: SeriesInput, credentials: Machine) -> dict[str, Any]:
    return performance_comparison(identifier, payload, scope(credentials, identifier))
