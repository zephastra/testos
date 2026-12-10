import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from testos_contracts import BrowserScenario, Run
from testos_storage.models import DataLeaseModel
from testos_storage.repository import _tenant_ids
from testos_storage.session import SessionLocal
from testos_storage.tenancy import tenant_scope

from .authorizations import LocalAuthorizationRegistry


def _lease(tenant: str, run_id: str, node: str, data: dict[str, Any], status: str) -> None:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.get(DataLeaseModel, run_id)
        if row and row.tenant_id != tenant:
            raise PermissionError("lease tenant mismatch")
        if row:
            row.data = data
            row.status = status
            row.updated_at = datetime.now(UTC)
        else:
            s.add(
                DataLeaseModel(
                    run_id=run_id,
                    tenant_id=tenant,
                    node_id=node,
                    provider="reference-sandbox/1",
                    status=status,
                    data=data,
                    updated_at=datetime.now(UTC),
                )
            )
        s.commit()


def prepare_data(
    run: Run, scenario: BrowserScenario, node: str, authorize: Callable[[str], None]
) -> tuple[BrowserScenario, dict[str, Any]]:
    key = os.getenv("TESTOS_FIXTURE_KEY")
    if not key:
        raise ValueError("隔离数据控制密钥未配置")
    if scenario.authorization not in {"local-reference-target", "compose-reference-target"}:
        raise ValueError("当前目标尚无受支持的隔离数据提供者")
    parsed = urlsplit(str(scenario.target_url))
    if parsed.path != "/sandbox/__TESTOS_RUN__/shop" or parsed.query or parsed.fragment:
        raise ValueError("隔离目标必须使用受支持的运行命名空间模板")
    base = f"{parsed.scheme}://{parsed.netloc}"
    namespace = run.id
    control = base + "/sandbox-control/" + namespace
    authorize(control)
    data = {
        "provider": "reference-sandbox/1",
        "namespace": namespace,
        "base_url": base,
        "cleanup_status": "PENDING",
        "initial_state": {"stock": 3, "coupon": "TEST10", "coupon_used": False, "orders": 0},
    }
    _lease(run.tenant_id, run.id, node, data, "PREPARING")
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as c:
        response = c.post(control, headers={"X-TestOS-Fixture-Key": key})
        response.raise_for_status()
        state = c.get(base + "/sandbox/" + namespace + "/state")
        state.raise_for_status()
        if state.json() != {"stock": 3, "coupon_used": False, "orders": 0}:
            raise ValueError("隔离空间初始状态不符合固定数据模板")
    _lease(run.tenant_id, run.id, node, data, "ACTIVE")
    spec = scenario.model_dump(mode="json")
    spec["target_url"] = str(scenario.target_url).replace("__TESTOS_RUN__", namespace)
    for step in spec["steps"]:
        if step.get("type") == "open" and isinstance(step.get("url"), str):
            step["url"] = step["url"].replace("__TESTOS_RUN__", namespace)
    return BrowserScenario.model_validate(spec), data


def cleanup_data(
    tenant: str, run_id: str, node: str, authorize: Callable[[str], None] | None = None
) -> dict[str, Any] | None:
    with tenant_scope(tenant), SessionLocal() as s:
        row = s.scalar(
            select(DataLeaseModel).where(
                DataLeaseModel.run_id == run_id, DataLeaseModel.tenant_id == tenant
            )
        )
        if not row:
            return None
        data = dict(row.data)
    base = data["base_url"]
    namespace = data["namespace"]
    control = base + "/sandbox-control/" + namespace
    # Recovery validates the recorded destination against the trusted reference registrations.
    if authorize:
        authorize(control)
    else:
        parsed = urlsplit(base)
        allowed = False
        for name in ("local-reference-target", "compose-reference-target"):
            target = LocalAuthorizationRegistry().get(name)
            if (
                target
                and parsed.hostname == target.host
                and parsed.port in target.ports
                and parsed.scheme in target.schemes
            ):
                allowed = True
        if not allowed:
            raise PermissionError("refusing fixture credential outside registered origin")
    try:
        data["cleanup_attempts"] = int(data.get("cleanup_attempts", 0)) + 1
        key = os.getenv("TESTOS_FIXTURE_KEY")
        if not key:
            raise ValueError("隔离数据清理密钥未配置")
        with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as c:
            response = c.delete(control, headers={"X-TestOS-Fixture-Key": key})
            response.raise_for_status()
            verified = c.get(base + "/sandbox/" + namespace + "/state")
            if verified.status_code != 404:
                raise ValueError("清理后仍能读取隔离数据")
        data["cleanup_status"] = "VERIFIED"
        _lease(tenant, run_id, node, data, "CLEANED")
        return data
    except Exception:
        data["cleanup_status"] = "FAILED"
        _lease(
            tenant,
            run_id,
            node,
            data,
            "FAILED" if data.get("cleanup_attempts", 0) < 5 else "MANUAL_REQUIRED",
        )
        raise


def recover_data_leases(node: str) -> None:
    for tenant in _tenant_ids():
        with tenant_scope(tenant), SessionLocal() as s:
            runs = list(
                s.scalars(
                    select(DataLeaseModel.run_id).where(
                        DataLeaseModel.tenant_id == tenant,
                        DataLeaseModel.node_id == node,
                        DataLeaseModel.status.not_in(["CLEANED", "MANUAL_REQUIRED"]),
                    )
                )
            )
        for run_id in runs:
            from testos_storage import get_run

            run = get_run(run_id, tenant)
            if run and run.execution_status.value in {"PENDING", "RUNNING"}:
                continue
            try:
                cleanup_data(tenant, run_id, node)
            except Exception:
                import logging

                logging.getLogger(__name__).exception("orphan fixture cleanup failed: %s", run_id)
