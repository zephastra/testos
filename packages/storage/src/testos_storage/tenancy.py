import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.orm import Session

_tenant_id: ContextVar[str | None] = ContextVar("testos_tenant_id", default=None)


def set_tenant_context(tenant_id: str | None) -> None:
    _tenant_id.set(tenant_id)


def current_tenant_context() -> str | None:
    return _tenant_id.get()


@contextmanager
def tenant_scope(tenant_id: str) -> Iterator[None]:
    token = _tenant_id.set(tenant_id)
    try:
        yield
    finally:
        _tenant_id.reset(token)


def install_rls_session_context() -> None:
    """Apply tenant context to every transaction when PostgreSQL RLS is enabled."""

    @event.listens_for(Session, "after_begin")
    def set_rls_tenant(session: Session, transaction: Any, connection: Any) -> None:
        if os.getenv("TESTOS_RLS_ENABLED", "false").lower() != "true":
            return
        tenant_id = current_tenant_context()
        if not tenant_id:
            raise RuntimeError("RLS is enabled but no tenant context was supplied")
        session.execute(
            text("SELECT set_config('testos.tenant_id', :tenant_id, true)"),
            {"tenant_id": tenant_id},
        )
