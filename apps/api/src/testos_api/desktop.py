"""Tenant-scoped desktop nodes. Only data-only model comparisons can be queued."""

import hashlib
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from testos_contracts import AccessContext, Permission
from testos_kernel.machines import compare, validate
from testos_storage.driver_lifecycle import node_access, save_node_access
from testos_storage.drivers import publish_node
from testos_storage.models import DriverTaskModel
from testos_storage.repository import _audit_model
from testos_storage.session import SessionLocal
from testos_storage.tenancy import tenant_scope

from .dependencies import get_access_context
from .driver_routes import _check, _event

router = APIRouter(prefix="/desktop")
Context = Annotated[AccessContext, Depends(get_access_context)]
Record = dict[str, Any]
DRIVER = "desktop-state-v1"


class Device(BaseModel):
    model_config = ConfigDict(extra="forbid")
    installation: str = Field(pattern=r"^[0-9a-f]{32}$")


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node: str = Field(pattern=r"^desk-[a-f0-9]{32}$")
    rule: Record
    candidate: Record


class Completion(Device):
    task: str = Field(max_length=64)
    result: Record


def identity(ctx: AccessContext, device: Device) -> str:
    _check(ctx, Permission.DRIVER_MANAGE, "nodes")
    key = "\0".join((ctx.tenant_id, ctx.principal_id, device.installation))
    return "desk-" + hashlib.sha256(key.encode()).hexdigest()[:32]


def enabled(ctx: AccessContext, node: str) -> None:
    if not any(n["id"] == node and n["enabled"] for n in node_access(ctx.tenant_id)):
        raise HTTPException(409, "Node is not attached or enabled")


@router.post("/register")
def register(data: Device, ctx: Context) -> Record:
    node = identity(ctx, data)
    if not any(n["id"] == node for n in node_access(ctx.tenant_id)):
        save_node_access(
            ctx.tenant_id,
            node,
            "TestOS Desktop · " + node[-6:],
            True,
            _event(ctx, node, "desktop.registered"),
        )
    enabled(ctx, node)
    return {"id": node}


@router.post("/heartbeat")
def heartbeat(data: Device, ctx: Context) -> Record:
    node = identity(ctx, data)
    enabled(ctx, node)
    publish_node(node, "windows", [])
    with tenant_scope(ctx.tenant_id), SessionLocal() as db:
        jobs = db.scalars(
            select(DriverTaskModel)
            .where(
                DriverTaskModel.tenant_id == ctx.tenant_id,
                DriverTaskModel.node_id == node,
                DriverTaskModel.driver_id == DRIVER,
                DriverTaskModel.status == "PENDING",
            )
            .order_by(DriverTaskModel.requested_at)
            .limit(1)
        )
        return {"id": node, "jobs": [{"id": j.id, **j.payload} for j in jobs]}


@router.post("/jobs")
def enqueue(data: Job, ctx: Context) -> Record:
    _check(ctx, Permission.DRIVER_MANAGE, "nodes")
    enabled(ctx, data.node)
    try:
        validate(data.rule)
        validate(data.candidate)
        compare(data.rule, data.candidate, limit=1)
    except ValueError as exc:
        raise HTTPException(422, "Invalid state models") from exc
    job_id = str(uuid4())
    with tenant_scope(ctx.tenant_id), SessionLocal() as db:
        db.add(
            DriverTaskModel(
                id=job_id,
                tenant_id=ctx.tenant_id,
                node_id=data.node,
                driver_id=DRIVER,
                status="PENDING",
                requested_at=datetime.now(UTC),
                payload={"rule": data.rule, "candidate": data.candidate},
            )
        )
        db.add(_audit_model(db, _event(ctx, job_id, "desktop.queued"))[0])
        db.commit()
    return {"id": job_id}


@router.post("/complete")
def complete(data: Completion, ctx: Context) -> Record:
    node = identity(ctx, data)
    enabled(ctx, node)
    with tenant_scope(ctx.tenant_id), SessionLocal() as db:
        job = db.scalar(
            select(DriverTaskModel)
            .where(
                DriverTaskModel.tenant_id == ctx.tenant_id,
                DriverTaskModel.id == data.task,
                DriverTaskModel.node_id == node,
                DriverTaskModel.driver_id == DRIVER,
            )
            .with_for_update()
        )
        if not job or job.status != "PENDING":
            raise HTTPException(409, "No pending task")
        expected = compare(job.payload["rule"], job.payload["candidate"])
        if expected != data.result:
            raise HTTPException(422, "Result mismatch")
        job.result = expected
        job.finished_at = datetime.now(UTC)
        job.status = "SUCCEEDED"
        db.add(_audit_model(db, _event(ctx, data.task, "desktop.completed"))[0])
        db.commit()
        return expected


@router.get("/jobs")
def jobs(ctx: Context) -> list[Record]:
    _check(ctx, Permission.DRIVER_READ, "nodes")
    with tenant_scope(ctx.tenant_id), SessionLocal() as db:
        rows = db.scalars(
            select(DriverTaskModel)
            .where(DriverTaskModel.tenant_id == ctx.tenant_id, DriverTaskModel.driver_id == DRIVER)
            .order_by(DriverTaskModel.requested_at.desc())
            .limit(30)
        )
        return [
            {"id": j.id, "node": j.node_id, "status": j.status, "result": j.result} for j in rows
        ]
