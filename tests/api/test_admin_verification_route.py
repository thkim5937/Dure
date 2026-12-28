"""E-05..E-07 /v1/admin/business-verifications. No network; data is fictional."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.infra.memory.admin_verification_repository import InMemoryAdminVerificationRepository
from app.main import app

STAFF = "11111111-1111-4111-8111-111111111111"
USER = "22222222-2222-4222-8222-222222222222"
BASE = "/v1/admin/business-verifications"
T0 = datetime(2026, 12, 25, 9, 0, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 28, 9, 30, 0, tzinfo=UTC)
ROUTES = [("get", BASE), ("post", f"{BASE}/1/approve"), ("post", f"{BASE}/1/reject")]


class Auth:
    def authenticate(self, credentials):
        if credentials not in ("staff", "user"):
            raise AuthenticationFailed("Authentication required.")
        return AuthenticatedOwner(owner_id=STAFF if credentials == "staff" else USER, business_id=None)


@pytest.fixture
def env():
    repo = InMemoryAdminVerificationRepository({STAFF}, lambda: NOW)
    repo.add_business(2, "Fictional B", "2222222222", "Owner B", T0 + timedelta(hours=1), 2)
    repo.add_business(1, "Fictional A", "1111111111", "Owner A", T0)
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: Auth()
    o[deps.get_admin_verification_repository] = lambda: repo
    yield type("Env", (), {"repo": repo, "client": TestClient(app, raise_server_exceptions=False)})
    o.clear()


def hdr(who="staff"):
    return {"Authorization": f"Bearer {who}"}


def send(env, method, url, who="staff", **kw):
    return env.client.request(method, url, headers=hdr(who) if who else {}, **kw)


@pytest.mark.parametrize("method, url", ROUTES)
def test_no_token_is_401(env, method, url):
    assert send(env, method, url, who=None).status_code == 401


@pytest.mark.parametrize("method, url", ROUTES)
def test_non_staff_is_403(env, method, url):
    res = send(env, method, url, who="user", **({"json": {"reason": "x"}} if url.endswith("reject") else {}))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "AUTH_FORBIDDEN"


@pytest.mark.parametrize("payload", [{}, {"reason": " "}, {"reason": "x" * 501}, {"reason": "x", "extra": 1}, "nope"])
def test_non_staff_with_invalid_reject_body_is_still_403(env, payload):
    res = send(env, "post", f"{BASE}/1/reject", who="user", json=payload)
    assert res.status_code == 403
    assert env.repo.status_of(1) == "pending"


def test_list_is_oldest_first_with_the_documented_fields(env):
    res = send(env, "get", BASE)
    assert res.status_code == 200
    assert res.json() == {
        "data": [
            {
                "business_id": 1, "business_name": "Fictional A", "business_number": "1111111111",
                "representative_name": "Owner A", "applied_at": "2026-12-25T09:00:00Z", "attempt_count": 1,
            },
            {
                "business_id": 2, "business_name": "Fictional B", "business_number": "2222222222",
                "representative_name": "Owner B", "applied_at": "2026-12-25T10:00:00Z", "attempt_count": 2,
            },
        ]
    }  # fmt: skip


def test_approve(env):
    res = send(env, "post", f"{BASE}/1/approve")
    assert res.status_code == 200, res.text
    assert res.json() == {"data": {"verification_status": "verified", "verified_at": "2026-12-28T09:30:00Z"}}
    assert [r["business_id"] for r in send(env, "get", BASE).json()["data"]] == [2]


def test_reject_strips_the_reason(env):
    seen = []
    real = env.repo.decide
    env.repo.decide = lambda *a: (seen.append(a), real(*a))[1]
    res = send(env, "post", f"{BASE}/1/reject", json={"reason": "  Name mismatch.  "})
    assert res.status_code == 200, res.text
    assert res.json() == {"data": {"verification_status": "rejected"}}
    assert seen == [(1, STAFF, "rejected", "Name mismatch.")]
    assert env.repo.status_of(1) == "rejected"


@pytest.mark.parametrize("action, body", [("approve", None), ("reject", {"reason": "No."})])
def test_unknown_business_is_404(env, action, body):
    res = send(env, "post", f"{BASE}/99/{action}", json=body)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("second", ["approve", "reject"])
def test_second_decision_is_409(env, second):
    assert send(env, "post", f"{BASE}/1/approve").status_code == 200
    res = send(env, "post", f"{BASE}/1/{second}", json={"reason": "No."})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "REQUEST_INVALID_STATE"


@pytest.mark.parametrize("payload", [{}, {"reason": ""}, {"reason": "   "}, {"reason": "x" * 501}, {"reason": "x", "extra": 1}])
def test_bad_reason_is_422(env, payload):
    res = send(env, "post", f"{BASE}/1/reject", json=payload)
    assert res.status_code == 422
    assert env.repo.status_of(1) == "pending"


def test_reason_of_500_characters_is_accepted(env):
    assert send(env, "post", f"{BASE}/1/reject", json={"reason": "x" * 500}).status_code == 200


@pytest.mark.parametrize("bad_id", ["0", "-1", "abc", "1.5"])
def test_bad_id_is_422(env, bad_id):
    assert send(env, "post", f"{BASE}/{bad_id}/approve").status_code == 422
    assert send(env, "post", f"{BASE}/{bad_id}/reject", json={"reason": "x"}).status_code == 422
