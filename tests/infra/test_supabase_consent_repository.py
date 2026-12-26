"""SupabaseConsentRepository against a fake transport: exact requests, no leaks. No network."""

import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.consents import ConsentItem, ConsentType
from app.infra.supabase.consent_repository import SupabaseConsentRepository
from tests.contract.test_consent_repository_contract import T0, UID, Clock

SECRET = "sb_secret_SENTINEL-KEY"
UPSTREAM = "SENTINEL-UPSTREAM-BODY"
ITEMS = [ConsentItem(ConsentType.PRIVACY_POLICY, True, "3")]


def make(handler, key=SECRET):
    return SupabaseConsentRepository(
        "https://x.test/auth/v1", SecretStr(key), Clock(), transport=httpx.MockTransport(handler)
    )


def test_get_then_put_exact_request():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"id": UID, "app_metadata": {"provider": "email"}})

    make(handler).record(UID, ITEMS)
    get, put = seen
    assert (get.method, str(get.url)) == ("GET", f"https://x.test/auth/v1/admin/users/{UID}")
    assert (put.method, str(put.url)) == ("PUT", f"https://x.test/auth/v1/admin/users/{UID}")
    for r in seen:
        assert r.headers["apikey"] == SECRET
        assert "authorization" not in r.headers  # sb_secret_ keys: apikey header only
    assert json.loads(put.content) == {
        "app_metadata": {
            "consents": {
                "privacy_policy": {"accepted": True, "version": "3", "recorded_at": "2026-12-26T08:00:00Z"}
            }
        }
    }


def test_legacy_service_role_jwt_also_sent_as_bearer():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"app_metadata": {}})

    make(handler, "eyJ.legacy.jwt").record(UID, ITEMS)
    assert seen[0].headers["authorization"] == "Bearer eyJ.legacy.jwt"


def test_unchanged_consent_does_not_put():
    stored = {"privacy_policy": {"accepted": True, "version": "3", "recorded_at": "2026-12-25T00:00:00Z"}}
    seen = []

    def handler(req):
        seen.append(req.method)
        return httpx.Response(200, json={"app_metadata": {"consents": stored}})

    got = make(handler).record(UID, ITEMS)
    assert seen == ["GET"]
    assert got[0].recorded_at.isoformat() == "2026-12-25T00:00:00+00:00" and got[0].recorded_at != T0


@pytest.mark.parametrize("fail_on", ["GET", "PUT"])
@pytest.mark.parametrize("kind", ["status", "timeout", "garbage"])
def test_upstream_failure_is_internal_error_and_leaks_nothing(fail_on, kind, caplog):
    caplog.set_level(logging.DEBUG)

    def handler(req):
        if req.method != fail_on:
            return httpx.Response(200, json={"app_metadata": {}})
        if kind == "timeout":
            raise httpx.ReadTimeout(f"timed out {req.url} {SECRET}")
        if kind == "garbage":
            return httpx.Response(200, text=UPSTREAM)
        return httpx.Response(500, json={"msg": UPSTREAM, "key": SECRET, "id": UID})

    with pytest.raises(AppError) as e:
        make(handler).record(UID, ITEMS)
    assert e.value.code == ErrorCode.INTERNAL_ERROR
    assert e.value.__cause__ is None
    assert e.value.__context__ is None or e.value.__suppress_context__  # tracebacks never show it
    shown = f"{e.value.message} {e.value.details} {caplog.text} {e.value!r}"
    for secret in (SECRET, UPSTREAM, UID):
        assert secret not in shown


def test_non_uuid_user_id_never_reaches_the_url():
    called = []

    def handler(req):
        called.append(req)
        return httpx.Response(200, json={})

    with pytest.raises(AppError):
        make(handler).record("../../x", ITEMS)
    assert called == []


def test_repr_hides_key():
    assert SECRET not in repr(make(lambda r: httpx.Response(200, json={})))
