"""M8-01: AI calls over the 15 s budget and real Anthropic transport failures map to 504/503 at the API."""
# ruff: noqa: F811 (the env fixture is reused from test_ai_ideas)

import json

import httpx
import pytest
from pydantic import SecretStr

from app.api import deps
from app.core.constants import AI_DISCLOSURE_TEXT
from app.domain.ai import ContentDraft, IdeaDraft
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.collab_request_service import utc_now
from app.domain.repositories import NewIdea
from app.infra.anthropic_ai import AnthropicAIProvider
from app.main import app
from tests.api.test_ai_ideas import HDR, env, err  # noqa: F401

KEY = "sk-dummy-SECRET-KEY-999"
E18 = ("/v1/ai/request-message", {"sender_business_id": 1, "receiver_business_id": 3, "collaboration_types": ["pop_up"]})


class SlowProvider:
    """Every call succeeds but advances the gateway's injected clock by 16 s."""

    def __init__(self, clock):
        self.clock, self.calls = clock, 0

    def _tick(self):
        self.calls += 1
        self.clock[0] += 16.0

    def generate_request_message(self, sender, receiver, collaboration_types, *, timeout_s=7.0):
        self._tick()
        return "hi"

    def generate_ideas(self, sender, receiver, collaboration_types, message, *, timeout_s=7.0):
        self._tick()
        return [IdeaDraft(f"t{i}", f"d{i}", f"e{i}") for i in range(3)]

    def generate_content(self, idea, sender, receiver, format, *, timeout_s=7.0):
        self._tick()
        return ContentDraft("T", "B", ("#a",))


def assert_envelope(res, status, code):
    err(res, status, code)
    error = res.json()["error"]
    assert error["details"] == [] and isinstance(error["message"], str) and error["message"]


@pytest.mark.parametrize("endpoint", ["E-18", "E-19", "E-22"])
def test_slow_provider_over_15s_is_504(env, endpoint):
    clock = [0.0]
    provider = SlowProvider(clock)
    o = app.dependency_overrides
    o[deps.get_ai_provider] = lambda: provider
    o[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(20, utc_now), lambda: clock[0])
    if endpoint == "E-18":
        res = env.client.post(E18[0], headers=HDR, json=E18[1])
    elif endpoint == "E-19":
        res = env.client.post(f"/v1/collab-requests/{env.accepted}/ideas", headers=HDR)
    else:
        idea = env.contents.add_ideas(env.accepted, [NewIdea("idea-title", "idea-desc")], None)[0]
        env.contents.select_idea(env.accepted, idea.id)
        res = env.client.post(f"/v1/collab-requests/{env.accepted}/contents", headers=HDR, json={"format": "post"})
    assert_envelope(res, 504, "AI_TIMEOUT")
    assert provider.calls == 1  # the slow call itself is not retried once the budget is spent
    stored_ideas = [i for i in env.contents.list_ideas(env.accepted) if i.title != "idea-title"]
    assert stored_ideas == [] and env.contents._posts == []
    assert env.projects.get_by_request(env.accepted).stage == "planning"


def _anthropic(handler):
    seen = []

    def h(request):
        seen.append(request)
        return handler(request)

    provider = AnthropicAIProvider(SecretStr(KEY), "m", transport=httpx.MockTransport(h))
    app.dependency_overrides[deps.get_ai_provider] = lambda: provider
    return seen


def _timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


def _valid(request):
    text = json.dumps({"draft": "안녕하세요"})
    return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]})


def test_anthropic_transport_errors_through_e18(env):
    post = lambda: env.client.post(E18[0], headers=HDR, json=E18[1])

    # Case A: ReadTimeout on every call -> 504 AI_TIMEOUT (one retry, then give up)
    seen = _anthropic(_timeout)
    res = post()
    assert_envelope(res, 504, "AI_TIMEOUT")
    assert len(seen) == 2 and KEY not in res.text

    # Case B: HTTP 429 -> 503 AI_UNAVAILABLE, exactly one transport call (no retry)
    seen = _anthropic(lambda r: httpx.Response(429, json={"error": {"type": "rate_limit_error", "message": "x"}}))
    res = post()
    assert_envelope(res, 503, "AI_UNAVAILABLE")
    assert len(seen) == 1 and KEY not in res.text

    # Case C: valid JSON-schema text block -> 200 with disclosure
    seen = _anthropic(_valid)
    res = post()
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["draft"] == "안녕하세요" and data["ai_generated"] is True and data["disclosure"] == AI_DISCLOSURE_TEXT
    assert len(seen) == 1 and KEY not in res.text
