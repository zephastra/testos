from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from testos_contracts import TargetAuthorization

from .models import AITargetModel
from .session import SessionLocal
from .tenancy import tenant_scope


class LocalAuthorizationRegistry:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        expires_at = now + timedelta(days=1)
        self._authorizations = {
            "local-reference-target": TargetAuthorization(
                id="local-reference-target",
                target="reference-target",
                host="127.0.0.1",
                ports=[9001],
                schemes=["http"],
                path_prefixes=["/work", "/sandbox/", "/sandbox-control/"],
                max_rate=1000,
                max_concurrency=100,
                max_duration_seconds=3600,
                proof_type="local-development",
                verified_at=now,
                expires_at=expires_at,
            ),
            "compose-reference-target": TargetAuthorization(
                id="compose-reference-target",
                target="reference-target",
                host="reference-target",
                ports=[9001],
                schemes=["http"],
                path_prefixes=["/work", "/sandbox/", "/sandbox-control/"],
                max_rate=1000,
                max_concurrency=100,
                max_duration_seconds=3600,
                proof_type="compose-development",
                verified_at=now,
                expires_at=expires_at,
            ),
        }

    def get(
        self, authorization_id: str, tenant_id: str | None = None
    ) -> TargetAuthorization | None:
        if authorization_id in self._authorizations:
            return self._authorizations[authorization_id]
        if tenant_id:
            with tenant_scope(tenant_id), SessionLocal() as s:
                row = s.get(AITargetModel, (tenant_id, authorization_id))
                if row:
                    return TargetAuthorization.model_validate(row.configuration)
        return None

    def list(self, tenant_id: str) -> list[TargetAuthorization]:
        with tenant_scope(tenant_id), SessionLocal() as s:
            rows = s.scalars(
                select(AITargetModel).where(AITargetModel.tenant_id == tenant_id)
            ).all()
            return list(self._authorizations.values()) + [
                TargetAuthorization.model_validate(m.configuration) for m in rows
            ]
