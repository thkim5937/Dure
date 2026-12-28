"""E-03 POST /v1/businesses. No network; data is fictional."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.infra.memory.business_registration_repository import InMemoryBusinessRegistrationRepository
from app.main import app

ALICE = "11111111-1111-4111-8111-111111111111"
URL = "/v1/businesses"
HDR = {"Authorization": "Bearer tok"}
NUMBER, REP = "9876543210", "Zzyzx Qwertyuiop"  # unlikely to appear in any other text
T0 = datetime(2026, 12, 28, 9, 0, 0, tzinfo=UTC)


class Auth:
    def authenticate(self, credentials):
        if credentials != "tok":
            raise AuthenticationFailed("Authentication required.")
        return AuthenticatedOwner(owner_id=ALICE, business_id=None)


class OwnsWhatItOwns:
    """Ownership for E-13 built on the same memory repository."""

    def __init__(self, repo):
        self.repo = repo

    def owns(self, owner_id, business_id):
        access = self.repo.get_business_access(business_id)
        return access is not None and access.owner_id == owner_id


@pytest.fixture
def env():
    clock = type("C", (), {"now": T0, "__call__": lambda self: self.now})()
    repo = InMemoryBusinessRegistrationRepository(clock)
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: Auth()
    o[deps.get_business_registration_repository] = lambda: repo
    o[deps.get_business_access_reader] = lambda: repo
    o[deps.get_business_ownership] = lambda: OwnsWhatItOwns(repo)
    yield type("Env", (), {"repo": repo, "clock": clock, "client": TestClient(app, raise_server_exceptions=False)})
    o.clear()


def body(**over):
    return {"business_number": NUMBER, "representative_name": REP, **over}


def post(env, payload, headers=HDR):
    return env.client.post(URL, headers=headers, json=payload)


def attempts_used(env):
    return env.repo._windows.get(ALICE, (None, 0))[1]


def test_created(env):
    res = post(env, body(business_name="Fictional Cafe", category="cafe", opening_date="2024-03-01"))
    assert res.status_code == 201, res.text
    assert res.json() == {"data": {"business_id": 1001, "verification_status": "pending"}}
    assert env.repo.get_business_access(1001).owner_id == ALICE


def test_defaults_applied(env):
    saved = []
    real = env.repo.register
    env.repo.register = lambda owner, a: (saved.append(a), real(owner, a))[1]
    assert post(env, body(representative_name=f"  {REP}  ")).status_code == 201
    a = saved[0]
    assert (a.business_name, a.category, a.opening_date) == ("(\ubbf8\uc785\ub825)", "other", None)
    assert a.representative_name == REP  # stripped


def test_no_token_is_401_and_uses_no_attempt(env):
    res = post(env, body(), headers={})
    assert res.status_code == 401 and res.json()["error"]["code"] == "AUTH_REQUIRED"
    assert attempts_used(env) == 0


@pytest.mark.parametrize(
    "payload",
    [
        body(business_number="987-654-3210"),
        body(business_number="98765"),
        body(business_number="9876543210\n"),
        body(business_number="98765432100"),
        body(representative_name="   "),
        body(representative_name=""),
        body(representative_name="x" * 101),
        body(business_name="  "),
        body(category="spaceship"),
        body(opening_date="not-a-date"),
        body(unknown="x"),
        body(owner_id="someone-else"),
        {"representative_name": REP},
        {"business_number": NUMBER},
    ],
)
def test_invalid_body_is_422_and_uses_no_attempt(env, payload):
    res = post(env, payload)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert attempts_used(env) == 0
    assert env.repo.get_business_access(1001) is None


def test_duplicate_number_is_409_and_counts_as_an_attempt(env):
    assert post(env, body()).status_code == 201
    res = post(env, body())
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "BUSINESS_NUMBER_DUPLICATE"
    assert attempts_used(env) == 2


def test_sixth_valid_attempt_in_ten_minutes_is_429(env):
    for i in range(5):
        assert post(env, body(business_number=f"{i:010d}")).status_code == 201
    res = post(env, body(business_number="0000000009"))
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert env.repo.get_business_access(1006) is None
    env.clock.now = T0 + timedelta(minutes=10)
    assert post(env, body(business_number="0000000009")).status_code == 201


def test_owner_comes_from_the_token_only(env):
    res = post(env, body(owner_id="33333333-3333-4333-8333-333333333333"))
    assert res.status_code == 422
    post(env, body())
    assert env.repo.get_business_access(1001).owner_id == ALICE


def test_number_and_name_never_appear_in_responses_or_logs(env, caplog):
    caplog.set_level(logging.DEBUG)
    responses = [
        post(env, body()),  # 201
        post(env, body()),  # 409
        post(env, body(business_number="98-76")),  # 422
        post(env, body(representative_name="")),  # 422
    ]
    assert [r.status_code for r in responses] == [201, 409, 422, 422]
    for r in responses:
        assert NUMBER not in r.text and REP not in r.text
    assert NUMBER not in caplog.text and REP not in caplog.text


def test_new_business_is_not_verified_for_e10_e13_e18(env):
    assert post(env, body()).json()["data"]["business_id"] == 1001
    calls = [
        env.client.post("/v1/recommendations?business_id=1001", headers=HDR),
        env.client.post(
            "/v1/collab-requests",
            headers=HDR,
            json={
                "sender_business_id": 1001,
                "receiver_business_id": 1,
                "source": "profile",
                "collaboration_types": ["other"],
            },
        ),
        env.client.post(
            "/v1/ai/request-message",
            headers=HDR,
            json={"sender_business_id": 1001, "receiver_business_id": 1, "collaboration_types": ["pop_up"]},
        ),
    ]
    for res in calls:
        assert res.status_code == 403, res.text
        assert res.json()["error"]["code"] == "BUSINESS_NOT_VERIFIED"
