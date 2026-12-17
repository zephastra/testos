"""Optional, immutable client summaries. No access to evaluator or execution tables."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import ProjectModel, ProjectSummaryModel
from .session import SessionLocal
from .tenancy import tenant_scope


def project(db: Session, tenant: str, identifier: str) -> ProjectModel:
    row = db.get(ProjectModel, (identifier, tenant), with_for_update=True)
    if not row:
        raise KeyError("unknown project")
    return row


def update_project(tenant: str, identifier: str, name: str, status: str) -> None:
    with tenant_scope(tenant), SessionLocal.begin() as db:
        p = project(db, tenant, identifier)
        p.name = name
        p.status = status


def publish_summary(tenant: str, principal: str, data: dict[str, Any]) -> bool:
    try:
        with tenant_scope(tenant), SessionLocal.begin() as db:
            p = project(db, tenant, data["project_id"])
            if p.status != "ACTIVE":
                raise ValueError("archived project")
            prior = db.get(ProjectSummaryModel, (tenant, principal, data["run_id"]))
            if prior:
                if prior.metadata_only != data:
                    raise ValueError("original summary retained")
                return False
            db.add(
                ProjectSummaryModel(
                    tenant_id=tenant,
                    created_by=principal,
                    run_id=data["run_id"],
                    project_id=p.id,
                    metadata_only=data,
                )
            )
            return True
    except IntegrityError as exc:
        raise ValueError("conflicting summary") from exc


def summaries(tenant: str, identifier: str) -> list[dict[str, Any]]:
    with tenant_scope(tenant), SessionLocal() as db:
        if not db.get(ProjectModel, (identifier, tenant)):
            raise KeyError("unknown project")
        return [
            dict(**row.metadata_only, source="client", created_by=row.created_by)
            for row in db.scalars(
                select(ProjectSummaryModel)
                .where(
                    ProjectSummaryModel.tenant_id == tenant,
                    ProjectSummaryModel.project_id == identifier,
                )
                .order_by(ProjectSummaryModel.received_at.desc())
                .limit(100)
            )
        ]
