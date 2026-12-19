import os
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from testos_observability import configure_observability
from testos_storage import set_tenant_context

from .account import router as account_router
from .admin import router as admin_router
from .ai_routes import router as ai_router
from .assets import router as assets_router
from .desktop import router as desktop_router
from .driver_routes import router as driver_router
from .impact import router as impact_router
from .independent import router as independent_router
from .integration_routes import router as integration_router
from .regression_routes import router as regression_router
from .routes import router

configure_observability("testos-api")

app = FastAPI(title="TestOS API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "TESTOS_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001",
    ).split(","),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-TestOS-Tenant-ID"],
)
app.include_router(router)
app.include_router(admin_router)
app.include_router(assets_router)
app.include_router(driver_router)
app.include_router(desktop_router)
app.include_router(account_router)
app.include_router(ai_router)


@app.middleware("http")
async def tenant_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Bind request tenant context for repository calls and optional PostgreSQL RLS."""
    tenant_id = request.headers.get("X-TestOS-Tenant-ID")
    set_tenant_context(tenant_id)
    try:
        return await call_next(request)
    finally:
        set_tenant_context(None)


def run() -> None:
    import uvicorn

    uvicorn.run("testos_api.main:app", host="0.0.0.0", port=8000)


app.include_router(regression_router)
app.include_router(impact_router)
app.include_router(independent_router)

app.include_router(integration_router)
