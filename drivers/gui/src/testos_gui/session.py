"""A disposable local test adapter owns the login. Browser pages never receive its cookie."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

START = "/__testos__/session"


class SessionScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    role: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    routes: list[str] = Field(min_length=1, max_length=128)


class RoleSession:
    """Use an independent request context per approved run. No retries or persisted state."""

    def __init__(self, origin: str, scope: SessionScope, client: Any):
        self.origin = origin
        self.scope = scope
        self.client = client
        self.failure = ""
        self.opened = False
        self.documents = 0

    def stop(self, reason: str) -> None:
        if not self.failure:
            self.failure = reason

    async def open(self) -> None:
        try:
            response = await self.client.get(self.origin + START, max_redirects=0, timeout=5000)
            try:
                if (
                    response.status != 204
                    or not response.headers.get("set-cookie")
                    or response.headers.get("x-testos-role") != self.scope.role
                ):
                    self.stop("session_not_confirmed")
                else:
                    self.opened = True
            finally:
                await response.dispose()
        except Exception:
            self.stop("session_not_confirmed")

    async def serve(self, route: Any, document: bool) -> None:
        request = route.request
        if (
            self.failure
            or not self.opened
            or request.method != "GET"
            or not request.url.startswith(self.origin + "/")
        ):
            self.stop("session_not_confirmed")
            await route.abort()
            return
        response = await self.client.get(request.url, max_redirects=0, timeout=5000)
        try:
            if response.status in (401, 403) or 300 <= response.status < 400:
                self.stop("session_access_lost")
            elif response.headers.get("x-testos-role") != self.scope.role:
                self.stop("session_role_mismatch")
            elif not document and response.status != 200:
                self.stop("session_resource_incomplete")
            elif document and (
                response.status != 200
                or response.headers.get("content-type", "").split(";")[0].strip().lower()
                != "text/html"
            ):
                self.stop("session_document_unconfirmed")
            if self.failure:
                await route.abort()
                return
            # No Set-Cookie, redirect or transport headers enter the renderer.
            headers = {
                k: v
                for k, v in response.headers.items()
                if k in ("content-type", "content-security-policy", "x-content-type-options")
            }
            if document:
                self.documents += 1
            await route.fulfill(status=response.status, headers=headers, body=await response.body())
        finally:
            await response.dispose()

    def evidence(self) -> dict[str, Any]:
        return dict(
            routes=len(self.scope.routes),
            role=self.scope.role,
            opened=self.opened,
            documents=self.documents,
            failure=self.failure,
        )
