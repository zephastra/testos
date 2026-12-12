"""Compare authorized GitHub commits without cloning or executing repository code."""

import json
import os
from functools import cache
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from testos_contracts import AccessContext, Permission, TestAsset
from testos_kernel.impact import impact
from testos_storage.models import RegressionExecutionModel
from testos_storage.regressions import list_regressions
from testos_storage.session import SessionLocal
from testos_storage.tenancy import tenant_scope

from .assets import _list
from .dependencies import get_access_context
from .deployment import deployment_status
from .regression_routes import _human, _permission, regression_result

router = APIRouter()
Sha = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class Repository(BaseModel):
    model_config = ConfigDict(extra="forbid", str_to_lower=True, str_strip_whitespace=True)
    repository: str = Field(max_length=150, pattern=r"^[a-z0-9-]+/[a-z0-9_-][a-z0-9_.-]*$")


class PullInput(Repository):
    number: int = Field(ge=1, le=2**31 - 1)


class CompareInput(Repository):
    base: Sha
    head: Sha


def github_headers(context: AccessContext | None, repo: str) -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    if not context or context.authentication_mode != "local":
        return headers
    try:
        config = json.loads(os.getenv("TESTOS_GITHUB_READ_TOKENS", "{}"))
        token = config.get(context.tenant_id, {}).get(repo)
        if token:
            if not context.roles.intersection({"owner", "admin", "operator"}):
                raise HTTPException(403, "Repository access denied")
            if (
                not isinstance(token, str)
                or not token.isascii()
                or not token.isalnum()
                and not token.replace("_", "").isalnum()
            ):
                raise ValueError
            headers["Authorization"] = "Bearer " + token
    except (ValueError, AttributeError):
        raise HTTPException(503, "Invalid GitHub reader configuration") from None
    return headers


def github(repo: str, path: str, context: AccessContext | None) -> dict[str, Any]:
    url = f"https://api.github.com/repos/{repo}/{path}"
    try:
        with httpx.stream(
            "GET",
            url,
            params={"per_page": 1} if path.startswith("compare/") else {},
            timeout=12,
            follow_redirects=False,
            headers=github_headers(context, repo),
        ) as response:
            if response.status_code in {403, 429}:
                raise HTTPException(429, "GitHub API rate limit or access denied")
            if response.status_code == 404:
                raise HTTPException(422, "Check repository access and commit or PR number")
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > 8_000_000:
                    raise HTTPException(422, "Compare response too large. Narrow the commit range.")
            payload = json.loads(data)
            if not isinstance(payload, dict):
                raise ValueError
            return payload
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Could not read GitHub response") from exc


def resolve_pull(query: PullInput, context: AccessContext | None) -> CompareInput:
    try:
        pr = github(query.repository, f"pulls/{query.number}", context)
        pair = CompareInput(
            repository=query.repository, base=pr["base"]["sha"], head=pr["head"]["sha"]
        )
        summary = github(query.repository, f"compare/{pair.base}...{pair.head}", context)
        return CompareInput(
            repository=query.repository, base=summary["merge_base_commit"]["sha"], head=pair.head
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(502, "Missing PR commit reference") from exc


def changed_files(
    query: CompareInput, *, include_patch: bool = False, context: AccessContext | None = None
) -> list[dict[str, str]]:
    try:
        payload = github(query.repository, f"compare/{query.base}...{query.head}", context)
        if payload["merge_base_commit"]["sha"] != query.base or payload["status"] != "ahead":
            raise HTTPException(422, "Base must be an ancestor of a different head commit")
        files = payload["files"]
        if len(files) >= 300:
            raise HTTPException(422, "Possibly truncated file list. Narrow the commit range.")
        output = []
        for f in files:
            old = f["previous_filename"] if f["status"] == "renamed" else ""
            output.append({"path": f["filename"], "previous": old, "status": f["status"]})
            if include_patch:
                output[-1]["patch"] = f.get("patch") or ""
        return output
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(502, "Could not read a complete GitHub comparison") from exc


@router.post("/change-impact")
def change_impact(
    query: CompareInput | PullInput, context: Annotated[AccessContext, Depends(get_access_context)]
) -> dict[str, Any]:
    _human(context)
    _permission(context, Permission.SCENARIO_READ)
    number = None
    if isinstance(query, PullInput):
        number = query.number
        query = resolve_pull(query, context)
    files = changed_files(query, context=context)
    paths = {p for f in files for p in (f["path"], f["previous"]) if p}
    regressions = list_regressions(context.tenant_id)
    if len(regressions) >= 500:
        raise HTTPException(422, "Regression list may be incomplete. Review manually.")
    with tenant_scope(context.tenant_id), SessionLocal() as session:
        model = RegressionExecutionModel
        executions = (
            select(model.regression_id, model.run_id)
            .where(model.tenant_id == context.tenant_id, model.commit_sha == query.head)
            .order_by(model.created_at, model.run_id)
        )
        latest = {reg: run for reg, run in session.execute(executions)}

    specs = {r["id"]: r["content"]["scenario"] for r in regressions}

    @cache
    def lookup(identifier: str) -> dict[str, Any] | None:
        if identifier not in latest:
            return None
        result = regression_result(identifier, latest[identifier], context)
        result["deployment"] = deployment_status(result, specs[identifier], query.repository)
        return result

    # An unconfirmed revision must not silently remove a previously approved scope.
    latest_rules: dict[str, TestAsset] = {}
    previous: dict[str, TestAsset] = {}
    for asset in _list(context, "requirement", False):
        current = latest_rules.setdefault(asset.id, asset)
        if not current.content["confirmed"] and asset.content["confirmed"]:
            previous.setdefault(asset.id, asset)
    requirements = list(latest_rules.values())
    for old in previous.values():
        requirements.append(old.model_copy(update={"content": {**old.content, "confirmed": False}}))

    analysis = impact(
        query.repository,
        query.head,
        paths,
        requirements,
        _list(context, "test_case", True),
        regressions,
        lookup,
    )
    return {**query.model_dump(), "pull_number": number, "files": files, **analysis}
