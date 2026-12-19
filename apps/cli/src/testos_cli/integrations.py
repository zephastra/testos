"""Machine-only client. Tokens never appear in URLs, result files or logs."""

import os
from typing import Any, cast
from urllib.parse import quote, urlsplit

import httpx


class IntegrationClient:
    def __init__(self, api: str | None = None, token: str | None = None):
        self.api = (api or os.getenv("TESTOS_API_URL") or "http://127.0.0.1:8000").rstrip("/")
        parsed = urlsplit(self.api)
        if (
            parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.scheme not in {"http", "https"}
            or not parsed.hostname
        ):
            raise ValueError("Use an HTTP(S) API URL without embedded credentials")
        if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Remote integration API requires HTTPS")
        self.token: str = token or os.getenv("TESTOS_INTEGRATION_TOKEN") or ""
        if not self.token:
            raise ValueError("Set TESTOS_INTEGRATION_TOKEN to a scoped integration credential")

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
            response = client.request(
                method,
                self.api + "/integrations/v1" + path,
                headers={"Authorization": "Bearer " + self.token},
                json=payload,
            )
            if not response.is_success:
                raise RuntimeError(
                    f"TestOS integration request failed: HTTP {response.status_code}"
                )
            return response.json()

    def list(self) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.request("GET", "/regressions"))

    def get(self, identifier: str) -> dict[str, Any]:
        return cast(
            dict[str, Any], self.request("GET", "/regressions/" + quote(identifier, safe=""))
        )

    def submit(
        self,
        identifier: str,
        request_id: str,
        build_ref: str,
        commit_sha: str,
        confirm_data_effects: bool,
    ) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self.request(
                "POST",
                "/regressions/" + quote(identifier, safe="") + "/execute",
                {
                    "request_id": request_id,
                    "build_ref": build_ref,
                    "commit_sha": commit_sha,
                    "confirm_data_effects": confirm_data_effects,
                },
            ),
        )

    def result(self, identifier: str, run_id: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self.request(
                "GET",
                "/regressions/"
                + quote(identifier, safe="")
                + "/runs/"
                + quote(run_id, safe="")
                + "/result",
            ),
        )

    def performance_comparison(
        self, identifier: str, baseline_run_id: str, repository: str
    ) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self.request(
                "POST",
                "/regressions/" + quote(identifier, safe="") + "/performance-comparison",
                {"baseline_run_id": baseline_run_id, "repository": repository},
            ),
        )
