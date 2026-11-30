"""M8-01: X-Request-Id and the error envelope on the real app (app.main:app), not a test-only app."""

import pytest
from fastapi.testclient import TestClient

from app.main import app

ERROR_KEYS = {"code", "message", "details"}


@pytest.fixture
def client():
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def test_health_200_has_request_id(client):
    res = client.get("/health")
    assert res.status_code == 200 and res.headers["X-Request-Id"]


def test_unauthenticated_e11_401_has_request_id_and_envelope(client):
    res = client.get("/v1/recommendations?business_id=1")
    assert res.status_code == 401 and res.headers["X-Request-Id"]
    body = res.json()
    assert set(body) == {"error"} and set(body["error"]) == ERROR_KEYS
    assert body["error"]["code"] == "AUTH_REQUIRED"


def test_unknown_path_404_has_request_id_and_envelope(client):
    res = client.get("/v1/does-not-exist")
    assert res.status_code == 404 and res.headers["X-Request-Id"]
    body = res.json()
    assert set(body) == {"error"} and set(body["error"]) == ERROR_KEYS
