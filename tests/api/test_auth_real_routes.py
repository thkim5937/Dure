"""M8-01: an anonymous Supabase JWT is rejected (401 AUTH_REQUIRED) by the real E-10, E-13 and E-19 routes."""

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.api import deps
from app.infra.auth.supabase_authenticator import SupabaseAuthenticator
from app.infra.auth.supabase_jwt import SupabaseJwtVerifier
from app.main import app
from tests.api.test_supabase_bearer_flow import AUDIENCE, ISSUER, FakeKeyProvider, make_token

E13_BODY = {
    "sender_business_id": 1,
    "receiver_business_id": 2,
    "source": "profile",
    "collaboration_types": ["other"],
}


@pytest.fixture
def anon_client():
    key = ec.generate_private_key(ec.SECP256R1())
    verifier = SupabaseJwtVerifier(ISSUER, AUDIENCE, FakeKeyProvider(key.public_key()))
    app.dependency_overrides[deps.get_authenticator] = lambda: SupabaseAuthenticator(verifier)
    token = make_token(key, is_anonymous=True)
    c = TestClient(app, raise_server_exceptions=False, headers={"Authorization": f"Bearer {token}"})
    yield c
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "method, path, json",
    [
        ("POST", "/v1/recommendations?business_id=1", None),  # E-10
        ("POST", "/v1/collab-requests", E13_BODY),  # E-13
        ("POST", "/v1/collab-requests/1/ideas", None),  # E-19
    ],
)
def test_anonymous_token_is_401_auth_required(anon_client, method, path, json):
    res = anon_client.request(method, path, json=json)
    assert res.status_code == 401, res.text
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"
