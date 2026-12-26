"""L2-02: JWKS key lookup failures log only exception class names, and the 401 is unchanged."""

import json
import logging
from typing import Annotated

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import current_owner, get_authenticator
from app.core.errors import register_exception_handlers
from app.domain.auth import AuthenticatedOwner
from app.infra.auth.supabase_authenticator import SupabaseAuthenticator
from app.infra.auth.supabase_jwt import JwksKeyProvider, SupabaseJwtVerifier
from tests.api.test_supabase_bearer_flow import AUDIENCE, ISSUER

JWKS_URL = "https://jwks-secret-host.test/.well-known/jwks.json"
SECRET_KID = "secret-kid-123"
LOGGER = "app.infra.auth.supabase_jwt"


@pytest.fixture(scope="module")
def private_key():
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def client(private_key):
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/protected")  # test-only route
    def protected(owner: Annotated[AuthenticatedOwner, Depends(current_owner)]):
        return {"owner_id": owner.owner_id}

    verifier = SupabaseJwtVerifier(ISSUER, AUDIENCE, JwksKeyProvider(JWKS_URL))
    app.dependency_overrides[get_authenticator] = lambda: SupabaseAuthenticator(verifier)
    return TestClient(app)


def _call(client, token):
    return client.get("/protected", headers={"Authorization": f"Bearer {token}"})


def _assert_clean(caplog, token):
    text = caplog.text
    for secret in (token, SECRET_KID, JWKS_URL, "jwks-secret-host"):
        assert secret not in text
    for part in token.split("."):
        assert part not in text


def test_connection_failure_logs_one_warning_with_class_name(client, private_key, monkeypatch, caplog):
    def down(self):
        raise jwt.PyJWKClientConnectionError(f"cannot reach {JWKS_URL}")

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", down)
    token = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "x"}, private_key, algorithm="ES256", headers={"kid": SECRET_KID}
    )
    with caplog.at_level(logging.DEBUG):
        res = _call(client, token)
    assert res.status_code == 401
    warnings = [r for r in caplog.records if r.name == LOGGER and r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "PyJWKClientConnectionError" in warnings[0].getMessage()
    assert warnings[0].exc_info is None
    _assert_clean(caplog, token)


def test_unknown_kid_logs_warning_with_class_name(client, private_key, monkeypatch, caplog):
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update(kid="some-other-kid", alg="ES256", use="sig")
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [jwk]})
    token = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "x"}, private_key, algorithm="ES256", headers={"kid": SECRET_KID}
    )
    with caplog.at_level(logging.DEBUG):
        res = _call(client, token)
    assert res.status_code == 401
    warnings = [r for r in caplog.records if r.name == LOGGER and r.levelno == logging.WARNING]
    assert len(warnings) >= 1
    assert "PyJWKClientError" in warnings[0].getMessage()
    _assert_clean(caplog, token)
