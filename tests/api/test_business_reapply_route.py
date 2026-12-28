"""E-04 POST /v1/businesses/{id}/verification. No network; data is fictional."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.domain.repositories import BusinessAccess
from app.infra.memory.business_registration_repository import InMemoryBusinessRegistrationRepository
from app.main import app

ALICE = "11111111-1111-4111-8111-111111111111"
BOB = "22222222-2222-4222-8222-222222222222"
HDR = {"Authorization": "Bearer tok"}
NUMBER, REP = "9876543210", "Zzyzx Qwertyuiop"
T0 = datetime(2026, 12, 28, 9, 0, 0, tzinfo=UTC)


class Auth:
    def authenticate(self, credentials):
        if credentials != "tok":
            raise AuthenticationFailed("Authentication required.")
        return AuthenticatedOwner(owner_id=ALICE, business_id=None)


@pytest.fixture
def env():
    clock = type("C", (), {"now": T0, "__call__": lambda self: self.now})()
    repo = InMemoryBusinessRegistrationRepository(clock)
    repo._businesses[1] = BusinessAccess(ALICE, "rejected")
    repo._businesses[2] = BusinessAccess(BOB, "rejected")
    repo._businesses[3] = BusinessAccess(ALICE, "pending")
    repo._businesses[4] = BusinessAccess(ALICE, "verified")
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: Auth()
    o[deps.get_business_registration_repository] = lambda: repo
    o[deps.get_business_access_reader] = lambda: repo
    yield type(
        "Env",
        (),
        {"repo": repo, "clock": clock, "client": TestClient(app, raise_server_exceptions=False)},
    )
    o.clear()


def body(**over):
    return {"business_number": NUMBER, "representative_name": REP, **over}


def post(env, payload, business_id=1, headers=HDR):
    return env.client.post(
        f"/v1/businesses/{business_id}/verification", headers=headers, json=payload
    )


def used(env):
    return env.repo._windows.get(ALICE, (None, 0))[1]


def test_ok_sets_pending(env):
    res = post(env, body(opening_date="2024-03-01"))
    assert res.status_code == 200, res.text
    assert res.json() == {"data": {"verification_status": "pending"}}
    assert env.repo.get_business_access(1).verification_status == "pending"
    assert post(env, body()).status_code == 409  # no longer rejected


def test_no_token_is_401(env):
    res = post(env, body(), headers={})
    assert res.status_code == 401 and used(env) == 0


def test_unknown_business_is_404(env):
    res = post(env, body(), business_id=999)
    assert res.status_code == 404 and res.json()["error"]["code"] == "NOT_FOUND"
    assert used(env) == 0


def test_other_owner_is_403(env):
    res = post(env, body(), business_id=2)
    assert res.status_code == 403 and res.json()["error"]["code"] == "AUTH_FORBIDDEN"
    assert used(env) == 0


@pytest.mark.parametrize("business_id", [3, 4])
def test_not_rejected_is_409(env, business_id):
    res = post(env, body(), business_id=business_id)
    assert res.status_code == 409 and res.json()["error"]["code"] == "REQUEST_INVALID_STATE"
    assert used(env) == 0


@pytest.mark.parametrize(
    "payload",
    [
        body(business_number="987-654-3210"),
        body(business_number="9876543210\n"),
        body(representative_name="   "),
        body(representative_name="x" * 101),
        body(opening_date="not-a-date"),
        body(business_name="x"),
        {"representative_name": REP},
        {"business_number": NUMBER},
    ],
)
def test_invalid_body_is_422(env, payload):
    res = post(env, payload)
    assert res.status_code == 422 and res.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert used(env) == 0


@pytest.mark.parametrize("business_id", ["0", "-1", "abc", str(2**63)])
def test_bad_business_id_is_422(env, business_id):
    assert post(env, body(), business_id=business_id).status_code == 422


def test_duplicate_number_is_409_and_counts(env):
    env.repo._numbers[NUMBER] = 2
    res = post(env, body())
    assert res.status_code == 409 and res.json()["error"]["code"] == "BUSINESS_NUMBER_DUPLICATE"
    assert used(env) == 1
    assert env.repo.get_business_access(1).verification_status == "rejected"


def test_sixth_attempt_is_429(env):
    env.repo._numbers[NUMBER] = 2
    for _ in range(5):
        assert post(env, body()).status_code == 409
    res = post(env, body(business_number="1111111111"))
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    env.clock.now = T0 + timedelta(minutes=10)
    assert post(env, body(business_number="1111111111")).status_code == 200


def test_number_and_name_never_in_responses_or_logs(env, caplog):
    caplog.set_level(logging.DEBUG)
    env.repo._numbers[NUMBER] = 2
    responses = [
        post(env, body()),
        post(env, body(business_number="98-76")),
        post(env, body(), business_id=3),
    ]
    for r in responses:
        assert NUMBER not in r.text and REP not in r.text
    assert NUMBER not in caplog.text and REP not in caplog.text
