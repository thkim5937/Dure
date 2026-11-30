"""M8-01: BUSINESS_NOT_VERIFIED guards through the API (supabase mode via deps, memory mode for E-18)."""

import pytest

from app.api import deps
from app.domain.repositories import BusinessAccess
from app.main import app
from tests.api.test_supabase_rest_base import (  # noqa: F401 (fixture)
    E13,
    E18,
    call,
    owner,
    supabase,
)


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("POST", "/v1/recommendations?business_id=1", None),  # E-10
        ("POST", "/v1/collab-requests", E13),  # E-13
    ],
    ids=["E-10", "E-13"],
)
def test_supabase_pending_sender_is_403_not_verified(supabase, method, path, body):  # noqa: F811
    fake = supabase({1: "pending"})
    res = call(1, method, path, body)
    assert res.status_code == 403, res.text
    assert res.json()["error"]["code"] == "BUSINESS_NOT_VERIFIED"
    assert fake.requests and all(r.method == "GET" for r in fake.requests)  # nothing was written


def test_memory_mode_e18_unverified_sender_403_and_ai_not_called():
    class Reader:
        def get_business_access(self, business_id):
            return BusinessAccess(owner(1), "pending")

    class Provider:
        calls = 0

        def generate_request_message(self, *a, **k):
            Provider.calls += 1
            return "x"

    from tests.api.test_supabase_rest_base import Auth

    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: Auth(owner(1))
    o[deps.get_business_access_reader] = lambda: Reader()
    o[deps.get_ai_provider] = lambda: Provider()
    try:
        res = call(1, "POST", "/v1/ai/request-message", E18)
    finally:
        o.clear()
    assert res.status_code == 403, res.text
    assert res.json()["error"]["code"] == "BUSINESS_NOT_VERIFIED"
    assert Provider.calls == 0
