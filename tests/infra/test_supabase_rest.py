import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.repositories import NotFoundInRepository
from app.infra.supabase_rest import SupabaseRestClient, UniqueViolation

KEY = "sekret-service-role-key"


def make(handler):
    return SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr(KEY), transport=httpx.MockTransport(handler)
    )


def err(status, **body):
    return lambda req: httpx.Response(status, json=body)


def test_headers_and_methods():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=[{"id": 1}])

    c = make(handler)
    assert c.select("t", {"id": "eq.1"}) == [{"id": 1}]
    c.insert("t", {"a": 1})
    c.update("t", {"id": "eq.1"}, {"a": 2})
    for r in seen:
        assert r.headers["apikey"] == KEY
        assert r.headers["authorization"] == f"Bearer {KEY}"
        assert r.headers["accept"] == "application/json"
        assert r.headers["content-type"] == "application/json"
    assert str(seen[0].url) == "https://x.test/rest/v1/t?id=eq.1"
    assert [r.method for r in seen] == ["GET", "POST", "PATCH"]
    assert "prefer" not in seen[0].headers
    assert seen[1].headers["prefer"] == seen[2].headers["prefer"] == "return=representation"
    assert json.loads(seen[2].content) == {"a": 2}


def test_update_zero_rows_is_empty_list():
    assert make(lambda r: httpx.Response(200, json=[])).update("t", {"id": "eq.9"}, {}) == []


def test_unique_violation_carries_constraint():
    c = make(err(409, code="23505", message='duplicate key value violates unique constraint "uq_pending"'))
    with pytest.raises(UniqueViolation) as e:
        c.insert("t", {})
    assert e.value.constraint == "uq_pending"


def test_foreign_key_is_not_found():
    with pytest.raises(NotFoundInRepository):
        make(err(409, code="23503", message="fk")).insert("t", {})


@pytest.mark.parametrize(
    "handler",
    [
        err(400, code="P0001", message="secret trigger text"),
        err(400, code="42P01", message="relation missing"),
        lambda r: httpx.Response(502, text="<html>bad gateway</html>"),
        lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("down")),
    ],
)
def test_everything_else_is_generic_500(handler):
    with pytest.raises(AppError) as e:
        make(handler).select("t")
    assert e.value.code is ErrorCode.INTERNAL_ERROR
    assert e.value.message == "Internal server error."
    assert "secret" not in str(e.value)


def test_key_never_leaks(caplog):
    caplog.set_level(logging.DEBUG)
    c = make(err(400, code="P0001", message="boom"))
    with pytest.raises(AppError) as e:
        c.select("t")
    assert KEY not in repr(c) + str(c) + str(e.value) + caplog.text
    assert "supabase GET t -> 400" in caplog.text


def test_unique_violation_is_already_exists():
    from app.domain.repositories import AlreadyExists

    c = make(err(409, code="23505", message='violates unique constraint "uq_a"', details="Key (x)=(1)"))
    with pytest.raises(AlreadyExists) as e:
        c.insert("t", {})
    assert isinstance(e.value, UniqueViolation) and e.value.constraint == "uq_a"


@pytest.mark.parametrize(
    "handler",
    [
        err(400, code="P0001", message="trigger said no"),
        lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
        lambda r: (_ for _ in ()).throw(httpx.TransportError("down")),
    ],
)
def test_dummy_key_and_trigger_text_absent_from_exception(handler):
    dummy = "test-service-role-key"
    c = SupabaseRestClient("https://x.test/rest/v1", SecretStr(dummy), transport=httpx.MockTransport(handler))
    assert dummy not in repr(c) + str(c)
    with pytest.raises(AppError) as e:
        c.update("t", {"id": "eq.1"}, {"a": 1})
    text = repr(e.value) + str(e.value) + e.value.message
    assert dummy not in text and "trigger said no" not in text
    assert e.value.code is ErrorCode.INTERNAL_ERROR
