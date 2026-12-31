import json
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.ai import AILimitExceeded
from app.infra.supabase.ai_usage_limiter import SupabaseDailyCallLimiter
from app.infra.supabase_rest import SupabaseRestClient

USER = "11111111-2222-4333-8444-555555555555"


def make(handler, now=datetime(2026, 12, 30, 23, 59, tzinfo=UTC), limit=20):
    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("k"), transport=httpx.MockTransport(handler))
    return SupabaseDailyCallLimiter(client, limit, lambda: now)


def test_rpc_path_and_arguments():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=True)

    make(handler).check_and_count(USER)
    assert seen[0].method == "POST" and seen[0].url.path == "/rest/v1/rpc/nook_consume_ai_call"
    assert json.loads(seen[0].content) == {
        "p_user_id": USER,
        "p_usage_date": "2026-12-30",
        "p_kind": "generation",
        "p_limit": 20,
    }


def test_false_raises_limit_exceeded():
    with pytest.raises(AILimitExceeded) as e:
        make(lambda r: httpx.Response(200, json=False), limit=5).check_and_count(USER)
    assert e.value.limit == 5


@pytest.mark.parametrize("body", [None, 1, "true", [], {"a": 1}])
def test_non_boolean_result_is_internal_error(body):
    with pytest.raises(AppError) as e:
        make(lambda r: httpx.Response(200, json=body)).check_and_count(USER)
    assert e.value.code == ErrorCode.INTERNAL_ERROR


@pytest.mark.parametrize("status", [400, 401, 404, 500])
def test_non_2xx_is_internal_error(status):
    with pytest.raises(AppError) as e:
        make(lambda r: httpx.Response(status, json={"code": "P0001", "message": "x"})).check_and_count(USER)
    assert e.value.code == ErrorCode.INTERNAL_ERROR


def test_date_follows_injected_utc_clock():
    dates = []

    def handler(req):
        dates.append(json.loads(req.content)["p_usage_date"])
        return httpx.Response(200, json=True)

    make(handler, datetime(2026, 12, 30, 23, 59, 59, tzinfo=UTC)).check_and_count(USER)
    make(handler, datetime(2026, 12, 31, 0, 0, 0, tzinfo=UTC)).check_and_count(USER)
    assert dates == ["2026-12-30", "2026-12-31"]
