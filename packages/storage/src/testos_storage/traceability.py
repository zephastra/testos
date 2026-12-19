from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from testos_contracts import AuditEvent, TestAsset

from .models import RunTraceModel, TestAssetModel
from .repository import _audit_model
from .session import SessionLocal
from .tenancy import tenant_scope


def _record(model: TestAssetModel) -> TestAsset:
    return TestAsset.model_validate(
        {
            "kind": model.kind,
            "id": model.id,
            "version": model.version,
            "tenant_id": model.tenant_id,
            "owner_principal_id": model.owner_principal_id,
            "created_at": model.created_at,
            "content": model.content,
        }
    )


def get_asset(tenant_id: str, kind: str, asset_id: str, version: int) -> TestAsset | None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(TestAssetModel, (tenant_id, kind, asset_id, version))
        return _record(model) if model else None


def list_assets(tenant_id: str, kind: str, *, latest: bool = True) -> list[TestAsset]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = session.scalars(
            select(TestAssetModel)
            .where(
                TestAssetModel.tenant_id == tenant_id,
                TestAssetModel.kind == kind,
            )
            .order_by(TestAssetModel.id, TestAssetModel.version.desc())
        ).all()
        records: list[TestAsset] = []
        seen: set[str] = set()
        for model in models:
            if not latest or model.id not in seen:
                records.append(_record(model))
            seen.add(model.id)
        return records


class AssetConflict(ValueError):
    """The local copy is based on a different cloud version."""


def save_asset(
    tenant_id: str,
    kind: str,
    asset_id: str,
    content: dict[str, Any],
    principal_id: str,
    event: AuditEvent,
    expected_version: int | None = None,
) -> TestAsset:
    with tenant_scope(tenant_id), SessionLocal() as session:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"{tenant_id}:{kind}:{asset_id}"},
        )
        previous = session.scalar(
            select(TestAssetModel)
            .where(
                TestAssetModel.tenant_id == tenant_id,
                TestAssetModel.kind == kind,
                TestAssetModel.id == asset_id,
            )
            .order_by(TestAssetModel.version.desc())
            .limit(1)
        )
        if expected_version is not None and expected_version != (
            previous.version if previous else 0
        ):
            raise AssetConflict("Asset changed; review both versions")
        model = TestAssetModel(
            tenant_id=tenant_id,
            kind=kind,
            id=asset_id,
            version=previous.version + 1 if previous else 1,
            owner_principal_id=principal_id,
            content=content,
            created_at=datetime.now(UTC),
        )
        session.add(model)
        audit, _ = _audit_model(
            session,
            event.model_copy(
                update={
                    "metadata": {"asset_version": model.version},
                }
            ),
        )
        session.add(audit)
        session.commit()
        return _record(model)


def get_run_trace(tenant_id: str, run_id: str) -> dict[str, Any] | None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(RunTraceModel, (tenant_id, run_id))
        return (
            {
                "run_id": model.run_id,
                "snapshot": model.snapshot,
                "results": model.results,
                "created_at": model.created_at.isoformat(),
            }
            if model
            else None
        )


def save_trace_results(tenant_id: str, run_id: str, results: list[dict[str, Any]]) -> None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.get(RunTraceModel, (tenant_id, run_id))
        if model is not None:
            model.results = results
            session.commit()


def list_run_traces(tenant_id: str) -> list[dict[str, Any]]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = session.scalars(
            select(RunTraceModel)
            .where(
                RunTraceModel.tenant_id == tenant_id,
            )
            .order_by(RunTraceModel.created_at.desc())
        ).all()
        return [
            {
                "run_id": m.run_id,
                "snapshot": m.snapshot,
                "results": m.results,
                "created_at": m.created_at.isoformat(),
            }
            for m in models
        ]
