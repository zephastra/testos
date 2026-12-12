import os
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from testos_api.dependencies import get_access_context
from testos_api.main import app
from testos_contracts import AccessContext, PrincipalKind, RunObservations
from testos_driver_sdk import DriverRegistry
from testos_evidence import FileSystemEvidenceStore
from testos_k6.plugin import MANIFEST, K6Adapter
from testos_storage.models import TenantModel
from testos_storage.session import SessionLocal
from testos_worker import RunService

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL"), reason="requires isolated PostgreSQL"
)


class ObservedDriver:
    name = "k6"
    version = "test"

    def capabilities(self):
        return {}

    def validate(self, scenario):
        pass

    def prepare(self, context):
        context.workdir.mkdir(parents=True, exist_ok=True)

    def stimulate(self, context, scenario):
        assert parse_qs(urlsplit(str(scenario.target_url)).query) == {"variant": ["boundary"]}
        assert any(
            s.metric == "http_req_duration" and s.expression == "p(95)<500" for s in scenario.slo
        )

    def observe(self, context, scenario):
        return RunObservations(
            run_id=context.run_id,
            metrics={"http_req_duration.p95": 42.0, "http_req_failed.rate": 0.0},
            request_count=100,
            steady_state_seconds=2,
            generator_cpu_max=0.1,
        )

    def health(self, context):
        return {"returncode": 0}

    def cleanup(self, context):
        pass


def test_versioned_links_data_and_coverage_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr("testos_api.routes.select_execution_binding", lambda *args: None)
    tenant = "trace-" + uuid4().hex
    context = AccessContext(
        tenant_id=tenant, principal_id="owner", principal_kind=PrincipalKind.HUMAN, roles={"owner"}
    )
    with SessionLocal() as session:
        session.add(TenantModel(id=tenant, name="Trace test", status="ACTIVE"))
        session.commit()
    app.dependency_overrides[get_access_context] = lambda: context
    monkeypatch.setenv("TESTOS_EVIDENCE_DIR", str(tmp_path))
    try:
        client = TestClient(app)
        requirement = {
            "id": "req",
            "title": "Response latency",
            "code_scope": {"repository": "team/shop", "paths": ["orders/"]},
            "description": "Latency requirement",
            "source_ref": "spec#latency",
            "source_version": "v1",
            "confirmed": True,
            "criteria": [{"id": "latency", "description": "p95 below 500ms"}],
        }
        response = client.post("/requirements", json=requirement)
        assert response.status_code == 200, response.text
        assert response.json()["version"] == 1
        dataset = {
            "id": "data",
            "title": "Boundary data",
            "parameters": {"variant": "boundary"},
            "preparation": "Prepare target",
            "cleanup": "Remove created records",
        }
        assert client.post("/datasets", json=dataset).status_code == 200
        case = {
            "id": "case",
            "title": "Latency check",
            "preconditions": "Target ready",
            "steps": ["Apply fixed load"],
            "expected_result": "p95 below 500ms",
            "dataset": {"id": "data", "version": 1},
            "checks": [
                {
                    "metric": "http_req_duration",
                    "expression": "p(95)<500",
                    "requirement": {"id": "req", "version": 1, "criterion_id": "latency"},
                }
            ],
        }
        assert client.post("/test-cases", json=case).status_code == 200
        assert client.get("/requirements/coverage").json()[0]["status"] == "NOT_RUN"
        scenario = {
            "id": "scenario-" + uuid4().hex,
            "target": "reference-target",
            "environment": "local",
            "authorization": "local-reference-target",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "2s", "target": 1}],
            "measurement": {"min_samples": 1},
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
            "test_cases": [{"id": "case", "version": 1}],
        }
        assert client.post("/scenarios", json=scenario).status_code == 200
        assert client.post("/runs", json=scenario).status_code == 422
        response = client.post("/runs?data_prepared=true", json=scenario)
        assert response.status_code == 200, response.text
        run = response.json()
        assert run["dataset_version"] == "data@1"
        registry = DriverRegistry()
        registry.register(MANIFEST, lambda: K6Adapter(engine=ObservedDriver()))
        service = RunService(
            driver_registry=registry,
            evidence_store=FileSystemEvidenceStore(tmp_path),
            address_resolver=lambda host, port: ["127.0.0.1"],
        )
        service.execute(run["id"])
        assert client.get("/requirements/coverage").json()[0]["status"] == "PASS"
        report = client.get(f"/runs/{run['id']}/report").json()
        assert report["traceability"]["snapshot"]["dataset"]["version"] == 1
        assert report["traceability"]["results"][0]["outcome"] == "PASS"
        monkeypatch.setattr(
            "testos_api.impact.changed_files",
            lambda _, **kwargs: [{"path": "orders/read.py", "previous": "", "status": "modified"}],
        )
        query = {"repository": "team/shop", "head": "b" * 40, "base": "a" * 40}

        def analyze():
            response = client.post("/change-impact", json=query)
            assert response.status_code == 200, response.text
            return response.json()

        assert analyze()["rules"][0]["status"] == "NO_REGRESSION"
        saved = client.post(
            "/regressions",
            json={"request_id": uuid4().hex, "source_run_id": run["id"], "title": "Order speed"},
        )
        assert saved.status_code == 200, saved.text
        assert analyze()["rules"][0]["status"] == "NOT_RUN"
        reg_id = saved.json()["id"]
        submitted = client.post(
            f"/regressions/{reg_id}/execute",
            json={
                "request_id": uuid4().hex,
                "build_ref": "staging",
                "commit_sha": query["head"],
                "confirm_data_effects": True,
            },
        )
        assert submitted.status_code == 200, submitted.text
        candidate = submitted.json()["run"]["id"]
        service.execute(candidate)
        data = analyze()
        assert data["rules"][0]["tests"][0]["run_id"] == candidate
        assert data["gate"] == "INCONCLUSIVE"  # No baseline at submission.
        query["head"] = "c" * 40
        assert analyze()["rules"][0]["status"] == "NOT_RUN"
        requirement["source_version"] = "v2"
        assert client.post("/requirements", json=requirement).json()["version"] == 2
        assert client.get("/requirements/coverage").json()[0]["status"] == "NEEDS_REVIEW"
        stale_response = client.post("/runs?data_prepared=true", json=scenario)
        stale_result = service.execute(stale_response.json()["id"])
        assert stale_result.release_decision.value == "UNDECIDED"
        dataset["parameters"] = {"variant": "changed"}
        assert client.post("/datasets", json=dataset).json()["version"] == 2
        frozen = client.get(f"/runs/{run['id']}/report").json()["traceability"]["snapshot"]
        assert frozen["requirements"][0]["version"] == 1
        assert frozen["dataset"]["content"]["parameters"] == {"variant": "boundary"}
        assert len(client.get("/requirements?latest=false").json()) == 2
        # A draft requirement can have passing measurements, but cannot release.
        requirement["confirmed"] = False
        requirement.pop("code_scope")
        assert client.post("/requirements", json=requirement).json()["version"] == 3
        case["checks"][0]["requirement"]["version"] = 3
        assert client.post("/test-cases", json=case).json()["version"] == 2
        scenario["id"] = "draft-" + uuid4().hex
        scenario["test_cases"][0]["version"] = 2
        draft_run = client.post("/runs?data_prepared=true", json=scenario).json()
        result = service.execute(draft_run["id"])
        assert result.outcome.value == "PASS"
        assert result.release_decision.value == "UNDECIDED"
        assert client.get("/requirements/coverage").json()[0]["status"] == "NEEDS_REVIEW"
        pending = analyze()
        assert pending["gate"] == "INCONCLUSIVE"
        assert pending["rules"][0]["status"] == "NEEDS_REVIEW"
        # One run cannot silently mix different dataset bindings.
        case["id"] = "case-without-data"
        case["dataset"] = None
        assert client.post("/test-cases", json=case).status_code == 200
        scenario["id"] = "mixed-" + uuid4().hex
        scenario["test_cases"].append({"id": case["id"], "version": 1})
        assert client.post("/runs?data_prepared=true", json=scenario).status_code == 422
        # A different tenant cannot resolve references to the first tenant's assets.
        other = AccessContext(
            tenant_id="other-" + uuid4().hex,
            principal_id="other",
            principal_kind=PrincipalKind.HUMAN,
            roles={"owner"},
        )
        app.dependency_overrides[get_access_context] = lambda: other
        assert client.get("/requirements").json() == []
        assert analyze()["rules"] == []
        assert client.post("/test-cases", json=case).status_code == 422
    finally:
        app.dependency_overrides.clear()
