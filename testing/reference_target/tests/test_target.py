from fastapi.testclient import TestClient

from testos_reference_target.main import app, state


def setup_function() -> None:
    state.latency_ms = 0.0
    state.error_rate = 0.0
    state.error_status = 500
    state.empty_response = False


def test_health() -> None:
    client = TestClient(app)
    assert client.get("/health").status_code == 200


def test_injected_error() -> None:
    client = TestClient(app)
    client.post("/faults", json={"error_rate": 1.0, "error_status": 503})
    assert client.get("/work").status_code == 503


def test_injected_latency() -> None:
    client = TestClient(app)
    client.post("/faults", json={"latency_ms": 10})
    response = client.get("/work")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
