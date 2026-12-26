"""E-23 POST /v1/me/consents and the AI consent guard (PRD BR-REQ-03, D-77). No network."""

import copy
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.core.errors import AppError, ErrorCode
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.domain.collab_request_service import utc_now
from app.infra.memory.consent_repository import InMemoryConsentRepository
from app.infra.memory.demo_world import DemoWorld
from app.main import app

ALICE = "11111111-1111-4111-8111-111111111111"
URL = "/v1/me/consents"
HDR = {"Authorization": "Bearer tok"}
AI_BODY = {"sender_business_id": 1, "receiver_business_id": 3, "collaboration_types": ["pop_up"]}
NOW = datetime(2026, 12, 26, 8, 0, 0, tzinfo=UTC)


class Auth:
    """Stands in for a token whose claims are read fresh from the store (a refreshed session)."""

    def __init__(self, repo):
        self.repo = repo

    def authenticate(self, credentials):
        if not credentials:
            raise AuthenticationFailed("Authentication required.")
        meta = copy.deepcopy(self.repo.metadata.get(ALICE, {}))
        return AuthenticatedOwner(owner_id=ALICE, business_id=None, app_metadata=meta)


@pytest.fixture
def env():
    repo = InMemoryConsentRepository(lambda: NOW)
    world = DemoWorld({1: ALICE})
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: Auth(repo)
    o[deps.get_consent_repository] = lambda: repo
    o[deps.get_demo_world] = lambda: world
    o[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(20, utc_now), time.monotonic)
    yield type("Env", (), {"repo": repo, "client": TestClient(app, raise_server_exceptions=False)})
    o.clear()


def post(env, body, headers=HDR):
    return env.client.post(URL, headers=headers, json=body)


def test_records_all_four_types(env):
    types = ["ai_external_transfer", "terms_of_service", "privacy_policy", "phone_collection"]
    res = post(env, {"consents": [{"type": t, "accepted": True} for t in types]})
    assert res.status_code == 200, res.text
    assert res.json() == {
        "data": {
            "consents": [
                {"type": t, "accepted": True, "version": "1", "recorded_at": "2026-12-26T08:00:00Z"}
                for t in types
            ]
        }
    }
    assert set(env.repo.metadata[ALICE]["consents"]) == set(types)


@pytest.mark.parametrize(
    "body",
    [
        {"consents": [{"type": "marketing", "accepted": True}]},  # unknown type
        {"consents": [{"type": "privacy_policy", "accepted": True, "user_id": "x"}]},  # unknown field
        {"consents": [{"type": "privacy_policy", "accepted": True}], "extra": 1},
        {"consents": [{"type": "privacy_policy", "accepted": "yes"}]},
        {"consents": []},
        {"consents": [{"type": "privacy_policy", "accepted": True}] * 2},  # same type twice
        {"consents": [{"type": "privacy_policy", "accepted": True, "version": ""}]},
    ],
)
def test_invalid_body_is_422(env, body):
    res = post(env, body)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert env.repo.metadata == {}


def test_no_token_is_401(env):
    res = post(env, {"consents": [{"type": "privacy_policy", "accepted": True}]}, headers={})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"


def test_repeat_keeps_original_time(env):
    body = {"consents": [{"type": "terms_of_service", "accepted": True, "version": "2"}]}
    first = post(env, body).json()
    env.repo._clock = lambda: datetime(2027, 1, 1, tzinfo=UTC)
    assert post(env, body).json() == first


def test_store_failure_is_standard_error(env):
    def boom(*_):
        raise AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")

    env.repo.record = boom
    res = post(env, {"consents": [{"type": "privacy_policy", "accepted": True}]})
    assert res.status_code == 500
    assert res.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Internal server error.", "details": []}
    }


def ai(env):
    return env.client.post("/v1/ai/request-message", headers=HDR, json=AI_BODY)


def test_guard_blocks_before_and_passes_after_recording(env):
    res = ai(env)
    assert res.status_code == 403 and res.json()["error"]["code"] == "CONSENT_REQUIRED"
    post(env, {"consents": [{"type": "terms_of_service", "accepted": True}]})  # other type: still blocked
    assert ai(env).status_code == 403
    post(env, {"consents": [{"type": "ai_external_transfer", "accepted": False}]})  # declined: blocked
    assert ai(env).status_code == 403
    post(env, {"consents": [{"type": "ai_external_transfer", "accepted": True}]})
    res = ai(env)
    assert res.status_code == 200, res.text


def test_guard_still_accepts_legacy_true(env):
    env.repo.metadata[ALICE] = {"consents": {"ai_external_transfer": True}}
    assert ai(env).status_code == 200


@pytest.mark.parametrize("value", [False, None, "true", 1, {}, {"accepted": "true"}, {"accepted": False}])
def test_guard_rejects_other_values(env, value):
    env.repo.metadata[ALICE] = {"consents": {"ai_external_transfer": value}}
    assert ai(env).json()["error"]["code"] == "CONSENT_REQUIRED"


def test_request_message_order_token_then_business_then_consent(env):
    no_token = env.client.post("/v1/ai/request-message", json={**AI_BODY, "sender_business_id": 999})
    assert no_token.status_code == 401
    unknown = env.client.post(
        "/v1/ai/request-message", headers=HDR, json={**AI_BODY, "sender_business_id": 999}
    )
    assert unknown.status_code == 404  # business check runs before consent (none recorded here)
    assert ai(env).json()["error"]["code"] == "CONSENT_REQUIRED"
