"""Verify a trusted deployment observer's signed record covering the run interval."""

import base64
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str
    run_id: str
    repository: str
    environment: str
    target_url: str
    build_ref: str
    commit_sha: str = Field(pattern="^[0-9a-f]{40}$")
    observed_from: AwareDatetime
    observed_until: AwareDatetime


def deployment_status(result: dict[str, Any], spec: dict[str, Any], repository: str) -> str:
    folder = os.getenv("TESTOS_DEPLOYMENT_PROOFS")
    key = os.getenv("TESTOS_DEPLOYMENT_PUBLIC_KEY")
    if not folder or not key:
        return "UNCONFIGURED"
    run = result["report"]["run"]
    execution = result["execution"]
    if not run.get("started_at") or not run.get("finished_at"):
        return "NO_INTERVAL"
    name = hashlib.sha256(
        json.dumps([run["tenant_id"], run["id"]], separators=(",", ":")).encode()
    ).hexdigest()
    try:
        with (Path(folder) / (name + ".json")).open("rb") as f:
            raw = f.read(16385)
        if len(raw) > 16384:
            return "INVALID"
        record = json.loads(raw)
        payload = base64.b64decode(record["payload"], validate=True)
        signature = base64.b64decode(record["signature"], validate=True)
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key, validate=True))
        public.verify(signature, b"testos-deployment-v1\0" + payload)
        obs = Observation.model_validate_json(payload)
        if (
            obs.tenant_id != run["tenant_id"]
            or obs.run_id != run["id"]
            or obs.environment != run["environment"]
            or obs.repository != repository
            or obs.target_url != spec["target_url"]
            or obs.build_ref != execution["build_ref"]
        ):
            return "WRONG_SCOPE"
        if not (
            obs.observed_from
            <= datetime.fromisoformat(run["started_at"])
            <= datetime.fromisoformat(run["finished_at"])
            <= obs.observed_until
        ):
            return "NO_INTERVAL"
        return "VERIFIED" if obs.commit_sha == execution["commit_sha"] else "MISMATCH"
    except FileNotFoundError:
        return "MISSING"
    except (OSError, InvalidSignature, ValueError, TypeError, KeyError):
        return "INVALID"
