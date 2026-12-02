import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.config import Settings
from backend.main import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(database=tmp_path / "api.sqlite3"))) as client:
        yield client


def wait_run(client, run_id):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] not in {"queued", "running"}:
            return run
        time.sleep(0.05)
    pytest.fail("Run did not finish")


def test_health_and_validation(client):
    assert client.get("/api/health").json()["engine"] == "live-subprocess"
    assert len(client.get("/api/scenarios").json()) == 3
    assert len(client.get("/api/dag").json()["nodes"]) == 4
    assert set(client.get("/api/config").json()) == {
        "llm_base_url",
        "llm_model",
        "has_server_key",
    }
    assert client.post("/api/runs", json={}).status_code == 422
    assert client.post("/api/runs", json={"scenario_id": "missing"}).status_code == 404
    assert client.get("/api/runs/nope").status_code == 404
    assert client.get("/api/runs?limit=0").status_code == 422
    assert client.post("/api/runs", content=b"x" * 100001).status_code == 413


def test_rest_websocket_replay_patch_and_metrics(client):
    response = client.post("/api/runs", json={"scenario_id": "async-race"})
    assert response.status_code == 202
    run_id = response.json()["id"]
    events = []
    with client.websocket_connect(f"/ws/runs/{run_id}") as websocket:
        while True:
            event = websocket.receive_json()
            events.append(event)
            if event["type"] == "run_finished":
                break
    run = wait_run(client, run_id)
    assert run["status"] == "passed", run
    assert run["attempts"] == 2
    saved = client.get(f"/api/runs/{run_id}/events").json()
    assert events == saved
    tail = client.get(f"/api/runs/{run_id}/events?after=3").json()
    assert tail == saved[3:]
    with client.websocket_connect(
        f"/ws/runs/{run_id}?after={saved[-2]['seq']}"
    ) as websocket:
        assert websocket.receive_json() == saved[-1]
    patch = client.get(f"/api/runs/{run_id}/patch")
    assert patch.status_code == 200
    assert patch.headers["x-patch-verified"] == "true"
    assert "--- a/app.py" in patch.text
    assert "attachment" in patch.headers["content-disposition"]
    assert client.get("/api/metrics").json()["passed_runs"] == 1
    assert client.get("/api/runs").json()[0]["id"] == run_id
    assert client.post(f"/api/runs/{run_id}/cancel").status_code == 409


def test_bearer_auth_and_websocket_origin(tmp_path):
    with TestClient(
        create_app(
            Settings(database=tmp_path / "auth.sqlite3", api_token="server-token")
        )
    ) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/runs").status_code == 401
        assert (
            client.get(
                "/api/runs", headers={"Authorization": "Bearer server-token"}
            ).status_code
            == 200
        )
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/ws/runs/nope", headers={"origin": "https://evil.example"}
            ) as websocket:
                websocket.receive_json()
        with client.websocket_connect("/ws/runs/nope") as websocket:
            websocket.send_json({"token": "wrong"})
            message = websocket.receive()
            assert message["code"] == 1008


def test_valid_websocket_auth_streams_a_real_run(tmp_path):
    with TestClient(
        create_app(
            Settings(database=tmp_path / "auth-live.sqlite3", api_token="access-token")
        )
    ) as client:
        run_id = client.post(
            "/api/runs",
            json={"scenario_id": "async-race"},
            headers={"Authorization": "Bearer access-token"},
        ).json()["id"]
        with client.websocket_connect(
            f"/ws/runs/{run_id}", headers={"origin": "http://localhost:5173"}
        ) as websocket:
            websocket.send_json({"token": "access-token"})
            while True:
                event = websocket.receive_json()
                if event["type"] == "run_finished":
                    assert event["data"]["status"] == "passed"
                    break


def test_byok_configuration_is_never_persisted(client):
    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "sql-auth",
            "mode": "byok",
            "provider": {
                "api_key": "super-private-key",
                "base_url": "http://127.0.0.1:1/v1",
                "model": "test",
            },
        },
    )
    run_id = response.json()["id"]
    run = wait_run(client, run_id)
    assert run["status"] == "error"
    assert "super-private-key" not in str(run)
    assert "super-private-key" not in client.get(f"/api/runs/{run_id}/events").text
    assert "HTTPS" in run["error"]
