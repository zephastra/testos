import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import pytest
import uvicorn
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from testos_api.driver_routes import _event
from testos_api.main import app
from testos_contracts import AccessContext, PrincipalKind, TargetAuthorization
from testos_driver_sdk import discover_drivers
from testos_evidence import FileSystemEvidenceStore
from testos_storage.driver_lifecycle import (
    complete_installation_check,
    installation_action,
    save_installation,
    save_node_access,
)
from testos_storage.drivers import publish_node
from testos_storage.models import AIProviderModel, MembershipModel, TenantModel, UserModel
from testos_storage.security import hash_password
from testos_storage.session import SessionLocal
from testos_worker import RunService
from testos_worker.ai_planner import process_one
from testos_worker.fixtures import recover_data_leases

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL") or os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1",
    reason="requires isolated PostgreSQL and real Chromium",
)


@contextmanager
def serve(asgi):
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(asgi, log_level="error"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_AUTH_MODE", "local")
    monkeypatch.setenv("TESTOS_SECRET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("TESTOS_FIXTURE_KEY", "fixture-test-key")
    monkeypatch.setenv("TESTOS_REFERENCE_DATA_DB", str(tmp_path / "sandboxes.sqlite"))
    monkeypatch.setenv("TESTOS_EVIDENCE_DIR", str(tmp_path / "evidence"))
    tenant = "ai-" + uuid4().hex
    user_id = uuid4().hex
    principal = "user:" + user_id
    password = "account-test-password-012345"
    email = user_id + "@example.test"
    with SessionLocal() as s:
        s.add(TenantModel(id=tenant, name=tenant, status="ACTIVE"))
        s.add(
            UserModel(
                id=user_id,
                email=email,
                display_name="AI Tester",
                provider="local",
                subject=email,
                password_hash=hash_password(password),
                status="ACTIVE",
            )
        )
        s.flush()
        s.add(
            MembershipModel(
                tenant_id=tenant,
                user_id=user_id,
                principal_id=principal,
                roles=["owner"],
                status="ACTIVE",
            )
        )
        s.commit()
    context = AccessContext(
        tenant_id=tenant,
        principal_id=principal,
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
    )
    def event():
        return _event(context, "test-ai", "test")
    node = "node-" + uuid4().hex
    registry = discover_drivers()
    driver = registry.create("playwright")
    probe = driver.self_test()
    assert probe.available, probe.reason
    publish_node(
        node,
        "test",
        [
            {
                "manifest": driver.manifest.model_dump(mode="json"),
                "probe": probe.model_dump(mode="json"),
            }
        ],
    )
    save_node_access(tenant, node, "Test worker", True, event())
    connection = save_installation(tenant, "playwright", node, driver.manifest.version, {}, event())
    installation_action(tenant, connection["id"], "check", event())
    complete_installation_check(
        tenant, connection["id"], connection["revision"], probe.model_dump(mode="json")
    )
    installation_action(tenant, connection["id"], "enable", event())
    previous = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    client = TestClient(app)
    login = client.post(
        "/auth/login", json={"email": email, "password": password, "tenant_id": tenant}
    )
    assert login.status_code == 200, login.text
    client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
    yield {
        "tenant": tenant,
        "node": node,
        "registry": registry,
        "client": client,
        "tmp": tmp_path,
        "email": email,
        "password": password,
    }
    client.close()
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous)


def valid_plan(isolated=False):
    steps = [
        {
            "type": "assert",
            "assertion": {
                "kind": "text_contains",
                "locator": {"strategy": "css", "value": "body"},
                "text": "Ready",
            },
        }
    ]
    quote = "正文包含 Ready"
    expected = quote
    if isolated:
        quote = "使用 TEST10 下单，库存从 3 减为 2"
        expected = "订单成功，优惠10，剩余库存：2"
        steps = [
            {"type": "type", "locator": {"strategy": "css", "value": "#coupon"}, "text": "TEST10"},
            {"type": "click", "locator": {"strategy": "css", "value": "#place-order"}},
            {
                "type": "wait_for",
                "condition": {
                    "kind": "visible",
                    "locator": {"strategy": "text", "value": "订单成功"},
                },
            },
            {
                "type": "assert",
                "assertion": {
                    "kind": "text_contains",
                    "locator": {"strategy": "css", "value": "#result"},
                    "text": "优惠10",
                },
            },
            {
                "type": "assert",
                "assertion": {
                    "kind": "text_contains",
                    "locator": {"strategy": "css", "value": "#stock"},
                    "text": "剩余库存：2",
                },
            },
        ]
    return {
        "title": "优惠券验证" if isolated else "页面验证",
        "summary": "按提供的验收标准执行",
        "requirements": [
            {"id": "r1", "title": "验收", "source_quote": quote, "expected_result": expected}
        ],
        "cases": [{"id": "c1", "title": "固定检查", "requirement_id": "r1", "steps": steps}],
        "questions": [],
        "limitations": ["仅覆盖本次提供的需求"],
        "data_effects": "独立命名空间并验证清理" if isolated else "仅页面检查",
    }


@contextmanager
def model_server(plan):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(payload)
            body = json.dumps(
                {
                    "model": "contract-test-model",
                    "choices": [
                        {
                            "message": {"content": json.dumps(plan, ensure_ascii=False)},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"total_tokens": 123},
                },
                ensure_ascii=False,
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def configure_and_plan(ws, base, request, plan):
    c = ws["client"]
    with model_server(plan) as (model, calls):
        r = c.put(
            "/ai/provider",
            json={"base_url": model, "model": "contract-test-model", "api_key": "test-private-key"},
        )
        assert r.status_code == 200, r.text
        assert "test-private-key" not in r.text
        with SessionLocal() as s:
            assert "test-private-key" not in s.get(AIProviderModel, ws["tenant"]).encrypted_key
        request = {**request, "request_id": uuid4().hex}
        r = c.post("/ai/tasks", json=request)
        assert r.status_code == 202, r.text
        task = r.json()
        duplicate = c.post("/ai/tasks", json=request)
        assert duplicate.json()["id"] == task["id"]
        assert process_one(ws["node"])
        result = c.get("/ai/tasks/" + task["id"]).json()
        assert result["status"] == "READY", result
        assert len(calls) == 1 and "test-private-key" not in json.dumps(calls)
        return result, calls


def execute_twice(ws, task, registry=None):
    c = ws["client"]
    service = RunService(
        driver_registry=ws["registry"],
        evidence_store=FileSystemEvidenceStore(ws["tmp"] / "evidence"),
        node_id=ws["node"],
        authorization_registry=registry,
    )
    records = []
    for _ in range(2):
        key = uuid4().hex
        payload = {
            "plan_hash": task["data"]["plan_hash"],
            "confirm_acceptance": True,
            "confirm_data_effects": True,
            "idempotency_key": key,
        }
        r = c.post("/ai/tasks/" + task["id"] + "/execute", json=payload)
        assert r.status_code == 200, r.text
        replay = c.post("/ai/tasks/" + task["id"] + "/execute", json=payload)
        assert replay.json()["id"] == r.json()["id"]
        run = service.execute(r.json()["id"])
        assert run.outcome.value == "PASS", run.reasons
        report = c.get("/runs/" + run.id + "/report")
        assert report.status_code == 200, report.text
        records.append(report.json())
    coverage = c.get("/requirements/coverage").json()
    assert any(r["status"] == "PASS" for r in coverage)
    return records


def test_real_browser_replay_needs_no_model_and_preserves_trace(workspace):
    target = FastAPI()

    @target.get("/landing", response_class=HTMLResponse)
    def page():
        return "<h1>Ready</h1>"

    with serve(target) as base:
        c = workspace["client"]
        r = c.post(
            "/ai/targets", json={"id": "staging-site", "url": base + "/", "authorized": True}
        )
        assert r.status_code == 201, r.text
        task, calls = configure_and_plan(
            workspace,
            base,
            {
                "goal": "验证页面",
                "requirements": "正文包含 Ready",
                "target_url": base + "/landing",
                "target": "staging-site",
                "authorization": "staging-site",
                "timeout_seconds": 30,
            },
            valid_plan(),
        )
        # The model server is already stopped: both runs must use only frozen steps.
        records = execute_twice(workspace, task)
        assert len(calls) == 1
        assert records[0]["run"]["config_hash"] == records[1]["run"]["config_hash"]
        assert all(r["traceability"]["results"][0]["outcome"] == "PASS" for r in records)
        bad = workspace["client"].post(
            "/ai/tasks/" + task["id"] + "/execute",
            json={
                "plan_hash": "0" * 64,
                "confirm_acceptance": True,
                "confirm_data_effects": True,
                "idempotency_key": uuid4().hex,
            },
        )
        assert bad.status_code == 409


@pytest.mark.parametrize("failure_mode", [None, "cleanup", "step", "orphan"])
def test_isolated_coupon_runs_get_fresh_data_and_verified_cleanup(
    workspace, monkeypatch, failure_mode
):
    from testos_reference_target.main import app as target

    with serve(target) as base:
        port = int(base.rsplit(":", 1)[1])
        from testos_storage.targets import LocalAuthorizationRegistry

        class Registry(LocalAuthorizationRegistry):
            def get(self, name, tenant_id=None):
                if name == "local-reference-target":
                    now = datetime.now(UTC)
                    return TargetAuthorization(
                        id=name,
                        target="reference-target",
                        host="127.0.0.1",
                        ports=[port],
                        schemes=["http"],
                        path_prefixes=["/sandbox/", "/sandbox-control/"],
                        max_rate=1000,
                        max_concurrency=10,
                        max_duration_seconds=180,
                        proof_type="local-development",
                        verified_at=now,
                        expires_at=now + timedelta(days=1),
                    )
                return super().get(name, tenant_id)

        monkeypatch.setattr("testos_api.ai_routes.LocalAuthorizationRegistry", Registry)
        monkeypatch.setattr("testos_worker.ai_planner.LocalAuthorizationRegistry", Registry)
        monkeypatch.setattr("testos_worker.fixtures.LocalAuthorizationRegistry", Registry)
        task, calls = configure_and_plan(
            workspace,
            base,
            {
                "goal": "验证优惠券下单",
                "requirements": "使用 TEST10 下单，库存从 3 减为 2",
                "target_url": base + "/sandbox/__TESTOS_RUN__/shop",
                "data_mode": "isolated_reference",
                "timeout_seconds": 30,
            },
            valid_plan(True),
        )
        if failure_mode:
            import httpx
            from testos_contracts import ExecutionStatus
            from testos_storage import get_run, get_scenario, update_run
            from testos_storage.drivers import reconcile_node_runs
            from testos_worker.fixtures import prepare_data

            c = workspace["client"]
            response = c.post(
                "/ai/tasks/" + task["id"] + "/execute",
                json={
                    "plan_hash": task["data"]["plan_hash"],
                    "confirm_acceptance": True,
                    "confirm_data_effects": True,
                    "idempotency_key": uuid4().hex,
                },
            )
            assert response.status_code == 200, response.text
            run = get_run(response.json()["id"], workspace["tenant"])
            if failure_mode == "orphan":
                run.execution_status = ExecutionStatus.RUNNING
                update_run(run)
                prepare_data(
                    run,
                    get_scenario(run.scenario_id, workspace["tenant"]),
                    workspace["node"],
                    lambda _: None,
                )
                reconcile_node_runs(workspace["node"])
                assert get_run(run.id, workspace["tenant"]).execution_status.value == "UNKNOWN"
            else:
                if failure_mode == "cleanup":
                    original = httpx.Client.delete

                    def fail_delete(self, url, *args, **kwargs):
                        if str(url).startswith(base + "/sandbox-control/"):
                            raise httpx.ConnectError("injected cleanup failure")
                        return original(self, url, *args, **kwargs)

                    monkeypatch.setattr(httpx.Client, "delete", fail_delete)
                else:
                    from testos_gui.web import WebPlaywrightDriver

                    original_step = WebPlaywrightDriver.execute_step

                    async def fail_step(self, session_id, action, context):
                        if action["type"] == "click":
                            raise RuntimeError("injected action failure")
                        return await original_step(self, session_id, action, context)

                    monkeypatch.setattr(WebPlaywrightDriver, "execute_step", fail_step)
                service = RunService(
                    driver_registry=workspace["registry"],
                    evidence_store=FileSystemEvidenceStore(workspace["tmp"] / "evidence"),
                    node_id=workspace["node"],
                    authorization_registry=Registry(),
                )
                if failure_mode == "step":
                    with pytest.raises(RuntimeError, match="injected action failure"):
                        service.execute(run.id)
                else:
                    result = service.execute(run.id)
                    assert result.execution_status.value == "ERROR"
                    monkeypatch.setattr(httpx.Client, "delete", original)
                report = c.get("/runs/" + run.id + "/report").json()
                assert report["run"]["validity"] == "INVALID"
                assert report["data_lease"]["status"] == (
                    "FAILED" if failure_mode == "cleanup" else "CLEANED"
                )
            recover_data_leases(workspace["node"])
            from testos_storage.ai import get_data_lease

            assert get_data_lease(workspace["tenant"], run.id)["status"] == "CLEANED"
            assert (
                httpx.get(base + "/sandbox/" + run.id + "/state", trust_env=False).status_code
                == 404
            )
            assert len(calls) == 1
            return
        records = execute_twice(workspace, task, Registry())
        assert len(calls) == 1
        namespaces = []
        import httpx

        for report in records:
            lease = report["details"]["data_lifecycle"]
            assert lease["cleanup_status"] == "VERIFIED"
            namespaces.append(lease["namespace"])
            assert (
                httpx.get(
                    base + "/sandbox/" + lease["namespace"] + "/state", trust_env=False
                ).status_code
                == 404
            )
        assert len(set(namespaces)) == 2


def test_profile_is_self_scoped_and_password_revokes_sessions(workspace):
    c = workspace["client"]
    r = c.get("/account")
    assert r.status_code == 200 and r.json()["email"] == workspace["email"]
    r = c.patch("/account", json={"display_name": "Updated Tester", "roles": ["owner"]})
    assert r.status_code == 422
    r = c.patch("/account", json={"display_name": "Updated Tester"})
    assert r.status_code == 200 and r.json()["display_name"] == "Updated Tester"
    another = c.post(
        "/auth/login",
        json={
            "email": workspace["email"],
            "password": workspace["password"],
            "tenant_id": workspace["tenant"],
        },
    )
    second = another.json()["access_token"]
    assert c.post("/account/sessions/revoke-others").status_code == 200
    assert c.get("/auth/me", headers={"Authorization": "Bearer " + second}).status_code == 401
    assert (
        c.post(
            "/account/password",
            json={"current_password": "wrong", "new_password": "new-valid-password-123"},
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/account/password",
            json={
                "current_password": workspace["password"],
                "new_password": "new-valid-password-123",
            },
        ).status_code
        == 200
    )
    assert c.get("/auth/me").status_code == 401


def test_regression_baseline_machine_scope_and_actual_browser(workspace):
    import subprocess
    import sys

    from testos_storage.regressions import resolve_token

    c = workspace["client"]
    target = FastAPI()
    state = {"text": "Broken"}

    @target.get("/", response_class=HTMLResponse)
    def page():
        return "<h1>" + state["text"] + "</h1>"

    service = RunService(
        driver_registry=workspace["registry"],
        evidence_store=FileSystemEvidenceStore(workspace["tmp"] / "evidence"),
        node_id=workspace["node"],
    )
    with serve(target) as base:
        response = c.post(
            "/ai/targets", json={"id": "regression-target", "url": base + "/", "authorized": True}
        )
        assert response.status_code == 201, response.text
        scenario = {
            "kind": "browser",
            "id": "source-" + uuid4().hex,
            "target": "regression-target",
            "environment": "test",
            "authorization": "regression-target",
            "target_url": base + "/",
            "steps": [
                {
                    "type": "assert",
                    "assertion": {
                        "kind": "text_contains",
                        "locator": {"strategy": "css", "value": "h1"},
                        "text": "Ready",
                    },
                }
            ],
            "data_policy": {"mode": "page_checks"},
        }
        response = c.post("/runs", json=scenario)
        assert response.status_code == 200, response.text
        source = response.json()
        actual = service.execute(source["id"])
        assert actual.outcome.value == "FAIL", actual
        requirement = {
            "id": "business-rule",
            "title": "Readiness rule",
            "description": "The page must show Ready",
            "source_ref": "spec#ready",
            "source_version": "v1",
            "confirmed": True,
            "criteria": [{"id": "ready", "description": "h1 contains Ready"}],
        }
        assert c.post("/requirements", json=requirement).status_code == 200
        payload = {
            "request_id": uuid4().hex,
            "source_run_id": source["id"],
            "kind": "defect",
            "title": "Retain readiness regression",
            "rule": {"id": "business-rule", "version": 1, "criterion_id": "ready"},
            "step_index": 0,
        }
        response = c.post("/regressions", json=payload)
        assert response.status_code == 200, response.text
        regression = response.json()
        identifier = regression["id"]
        assert regression["content"]["scenario"]["steps"] == scenario["steps"]
        assert c.post("/regressions", json=payload).json()["id"] == identifier
        read_token = c.post(
            "/integration-tokens", json={"name": "read-only", "regression_ids": [identifier]}
        ).json()
        token = c.post(
            "/integration-tokens",
            json={"name": "CI", "regression_ids": [identifier], "allow_execute": True},
        ).json()
        assert "token" not in c.get("/integration-tokens").text
        machine = {"Authorization": "Bearer " + token["token"]}
        request = {
            "request_id": uuid4().hex,
            "build_ref": "baseline-build",
            "confirm_data_effects": True,
        }
        endpoint = "/integrations/v1/regressions/" + identifier
        assert (
            c.post(
                endpoint + "/execute",
                json=request,
                headers={"Authorization": "Bearer " + read_token["token"]},
            ).status_code
            == 403
        )
        assert c.get("/regressions", headers=machine).status_code == 401
        assert (
            c.get("/integrations/v1/regressions/not-permitted", headers=machine).status_code == 403
        )
        state["text"] = "Ready"
        first = c.post(endpoint + "/execute", json=request, headers=machine)
        assert first.status_code == 200, first.text
        first_id = first.json()["run"]["id"]
        assert (
            c.post(endpoint + "/execute", json=request, headers=machine).json()["run"]["id"]
            == first_id
        )
        assert service.execute(first_id).outcome.value == "PASS"
        result_url = endpoint + "/runs/" + first_id + "/result"
        assert c.get(result_url, headers=machine).json()["comparison"]["gate"] == "INCONCLUSIVE"
        response = c.put("/regressions/" + identifier + "/baseline", json={"run_id": first_id})
        assert response.status_code == 200, response.text
        assert c.get(result_url, headers=machine).json()["comparison"]["gate"] == "INCONCLUSIVE"
        request = {**request, "request_id": uuid4().hex, "build_ref": "candidate-build"}
        second = c.post(endpoint + "/execute", json=request, headers=machine).json()["run"]["id"]
        assert service.execute(second).outcome.value == "PASS"
        result = c.get(endpoint + "/runs/" + second + "/result", headers=machine).json()
        assert result["comparison"]["gate"] == "PASS", result
        state["text"] = "Broken"
        third = c.post(
            endpoint + "/execute",
            json={**request, "request_id": uuid4().hex, "build_ref": "broken-build"},
            headers=machine,
        ).json()["run"]["id"]
        assert service.execute(third).outcome.value == "FAIL"
        result = c.get(endpoint + "/runs/" + third + "/result", headers=machine).json()
        assert result["comparison"]["gate"] == "BLOCK", result
        assert result["comparison"]["checks"][0]["status"] == "REGRESSED"
        artifacts = result["report"]["artifacts"]
        index = next(i for i, a in enumerate(artifacts) if a["kind"] == "screenshot")
        assert c.get(f"/runs/{third}/artifacts/{index}").status_code == 200
        assert (
            c.put("/regressions/" + identifier + "/baseline", json={"run_id": third}).status_code
            == 422
        )
        # Exercise the actual CLI and official MCP client against the same real API.
        with serve(app) as api_base:
            env = {
                **os.environ,
                "TESTOS_API_URL": api_base,
                "TESTOS_INTEGRATION_TOKEN": token["token"],
            }
            output = workspace["tmp"] / "ci-pass"
            process = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "testos_cli.main",
                    "ci",
                    identifier,
                    "--request-id",
                    request["request_id"],
                    "--build-ref",
                    request["build_ref"],
                    "--confirm-data-effects",
                    "--output-dir",
                    str(output),
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert process.returncode == 0, process.stderr + process.stdout
            assert json.loads((output / "result.json").read_text())["comparison"]["gate"] == "PASS"
            assert (output / "junit.xml").is_file()
            assert token["token"] not in process.stdout + process.stderr
            import asyncio

            async def protocol_check():
                from mcp import ClientSession, StdioServerParameters
                from mcp.client.stdio import stdio_client

                parameters = StdioServerParameters(
                    command=sys.executable, args=["-m", "testos_cli.mcp_server"], env=env
                )
                async with stdio_client(parameters) as (reader, writer):
                    async with ClientSession(reader, writer) as mcp:
                        await mcp.initialize()
                        tools = await mcp.list_tools()
                        assert {t.name for t in tools.tools} == {
                            "list_regressions",
                            "get_regression",
                            "submit_regression",
                            "get_regression_result",
                        }
                        replay = await mcp.call_tool(
                            "submit_regression",
                            {
                                "regression_id": identifier,
                                "request_id": request["request_id"],
                                "build_ref": request["build_ref"],
                                "confirm_data_effects": True,
                            },
                        )
                        assert not replay.isError
                        listed = await mcp.call_tool("list_regressions", {})
                        assert not listed.isError
                        result = await mcp.call_tool(
                            "get_regression_result", {"regression_id": identifier, "run_id": second}
                        )
                        assert not result.isError
                        assert "PASS" in str(result.content)
                        denied = await mcp.call_tool(
                            "get_regression", {"regression_id": "outside-token-scope"}
                        )
                        assert denied.isError

            asyncio.run(protocol_check())
        tenant = workspace["tenant"]
        with SessionLocal() as session:
            from testos_storage.models import IntegrationTokenModel

            row = session.get(IntegrationTokenModel, (tenant, token["id"]))
            assert token["token"] not in row.token_hash
        assert resolve_token(token["token"]) is not None
        assert c.delete("/integration-tokens/" + token["id"]).status_code == 204
        assert c.get(endpoint, headers=machine).status_code == 401
        assert resolve_token(token["token"]) is None
        # Updating a business rule requires a new reviewed regression, not silent reuse.
        c.post("/requirements", json={**requirement, "source_version": "v2"})
        assert (
            c.post(
                "/regressions/" + identifier + "/execute",
                json={**request, "request_id": uuid4().hex},
            ).status_code
            == 409
        )
