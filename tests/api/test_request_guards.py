from typing import Annotated

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import (
    ai_consent,
    current_user,
    get_authenticator,
    get_business_access_reader,
    verified_business,
)
from app.core.errors import register_exception_handlers
from app.domain.repositories import BusinessAccess
from app.infra.auth.supabase_authenticator import SupabaseAuthenticator
from app.infra.auth.supabase_jwt import SupabaseJwtVerifier
from app.infra.memory.business_access import InMemoryBusinessAccess
from tests.api.test_supabase_bearer_flow import (
    AUDIENCE,
    ISSUER,
    USER_ID,
    FakeKeyProvider,
    make_token,
)

OTHER = "99999999-2222-4333-8444-555555555555"
ENVELOPE_KEYS = {"code", "message", "details"}


@pytest.fixture(scope="module")
def key():
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def client(key):
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/me")
    def me(user: Annotated[object, Depends(current_user)]):
        return {"ok": True}

    @app.get("/businesses/{business_id}/guarded")
    def guarded(access: Annotated[BusinessAccess, Depends(verified_business)]):
        return {"ok": True}

    @app.get("/ai")
    def ai(user: Annotated[object, Depends(ai_consent)]):
        return {"ok": True}

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret")

    verifier = SupabaseJwtVerifier(ISSUER, AUDIENCE, FakeKeyProvider(key.public_key()))
    app.dependency_overrides[get_authenticator] = lambda: SupabaseAuthenticator(verifier)
    store = InMemoryBusinessAccess(
        {
            1: BusinessAccess(USER_ID, "verified"),
            2: BusinessAccess(OTHER, "verified"),
            3: BusinessAccess(USER_ID, "pending"),
        }
    )
    app.dependency_overrides[get_business_access_reader] = lambda: store
    return TestClient(app, raise_server_exceptions=False)


def auth(key, **overrides):
    return {"Authorization": f"Bearer {make_token(key, **overrides)}"}


def assert_error(res, status, code):
    assert res.status_code == status
    body = res.json()
    assert set(body) == {"error"} and set(body["error"]) == ENVELOPE_KEYS
    assert body["error"]["code"] == code
    assert res.headers["X-Request-Id"]


def test_auth(client, key):
    assert_error(client.get("/me"), 401, "AUTH_REQUIRED")
    assert_error(client.get("/me", headers=auth(key, is_anonymous=True)), 401, "AUTH_REQUIRED")
    assert_error(client.get("/me", headers=auth(key, aud="other")), 401, "AUTH_REQUIRED")
    assert_error(client.get("/me", headers=auth(key, role="anon")), 401, "AUTH_REQUIRED")
    ok = client.get("/me", headers=auth(key))
    assert ok.status_code == 200 and ok.headers["X-Request-Id"]


def test_verified_business_order(client, key):
    h = auth(key)
    assert_error(client.get("/businesses/1/guarded"), 401, "AUTH_REQUIRED")
    assert_error(client.get("/businesses/404/guarded", headers=h), 404, "NOT_FOUND")
    assert_error(client.get("/businesses/2/guarded", headers=h), 403, "AUTH_FORBIDDEN")
    assert_error(client.get("/businesses/3/guarded", headers=h), 403, "BUSINESS_NOT_VERIFIED")
    ok = client.get("/businesses/1/guarded", headers=h)
    assert ok.status_code == 200 and ok.headers["X-Request-Id"]


def test_ai_consent(client, key):
    assert_error(client.get("/ai", headers=auth(key)), 403, "CONSENT_REQUIRED")
    off = auth(key, app_metadata={"consents": {"ai_external_transfer": False}})
    assert_error(client.get("/ai", headers=off), 403, "CONSENT_REQUIRED")
    on = auth(key, app_metadata={"consents": {"ai_external_transfer": True}})
    ok = client.get("/ai", headers=on)
    assert ok.status_code == 200 and ok.headers["X-Request-Id"]


def test_framework_and_500_errors_use_envelope(client, key):
    assert_error(client.get("/nope"), 404, "NOT_FOUND")
    assert_error(client.post("/me"), 405, "HTTP_ERROR")
    assert_error(
        client.get("/businesses/abc/guarded", headers=auth(key)), 422, "REQUEST_VALIDATION_FAILED"
    )
    res = client.get("/boom")
    assert_error(res, 500, "INTERNAL_ERROR")
    assert "secret" not in res.text


def test_request_id_echo_and_replace(client):
    assert (
        client.get("/me", headers={"X-Request-Id": "abc.DEF_1-2"}).headers["X-Request-Id"]
        == "abc.DEF_1-2"
    )
    assert (
        client.get("/boom", headers={"X-Request-Id": "keep-me"}).headers["X-Request-Id"]
        == "keep-me"
    )
    for bad in ("has space", "x" * 129, "bad/chars"):
        got = client.get("/me", headers={"X-Request-Id": bad}).headers["X-Request-Id"]
        assert got != bad and len(got) == 36


def test_already_exists_maps_to_409_through_real_handler():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.domain_errors import register_domain_error_handlers
    from app.core.errors import register_exception_handlers
    from app.domain.repositories import AlreadyExists

    app = FastAPI()
    register_exception_handlers(app)
    register_domain_error_handlers(app)

    @app.get("/dup")
    def dup():
        raise AlreadyExists("uq_x")

    r = TestClient(app, raise_server_exceptions=False).get("/dup")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "REQUEST_INVALID_STATE"
