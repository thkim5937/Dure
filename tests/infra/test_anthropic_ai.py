"""M6-02: Anthropic provider over httpx.MockTransport. No network, sentinel key only."""

import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from app.domain.ai import (
    ContentDraft,
    IdeaDraft,
    ProviderBadOutput,
    ProviderRateLimited,
    ProviderRejected,
    ProviderTimeout,
    ProviderTransientError,
    ShopSummary,
)
from app.infra.anthropic_ai import AnthropicAIProvider

KEY = "sk-sentinel-SECRET-123"
IDEA = IdeaDraft("t", "d", "e")
SHOP = ShopSummary("cafe", "Mapo", "20s", ("cozy",), ("evening",))


def reply(payload, stop="end_turn"):
    return {"stop_reason": stop, "content": [{"type": "text", "text": json.dumps(payload)}]}


def make(handler, **kw):
    seen = []

    def h(request):
        seen.append(request)
        return handler(request)

    p = AnthropicAIProvider(SecretStr(KEY), "claude-haiku-5-5", transport=httpx.MockTransport(h), **kw)
    return p, seen


def ok(payload):
    return lambda r: httpx.Response(200, json=reply(payload))


def test_request_url_headers_and_body():
    p, seen = make(ok({"draft": "hi"}))
    assert p.generate_request_message(SHOP, SHOP, ("event",)) == "hi"
    r = seen[0]
    assert str(r.url) == "https://api.anthropic.com/v1/messages"
    assert r.headers["authorization"] == f"Bearer {KEY}"
    assert r.headers["anthropic-version"] == "2026-10-21"
    assert r.headers["content-type"] == "application/json"
    assert "anthropic-workspace-id" not in r.headers
    body = json.loads(r.content)
    assert body["model"] == "claude-haiku-5-5"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False


def test_workspace_header_only_when_set():
    p, seen = make(ok({"draft": "hi"}), workspace_id="wrkspc_1")
    p.generate_request_message(SHOP, SHOP, ("event",))
    assert seen[0].headers["anthropic-workspace-id"] == "wrkspc_1"


@pytest.mark.parametrize("method", ["msg", "ideas", "content"])
def test_all_schemas_closed_without_length_limits(method):
    payloads = {
        "msg": {"draft": "x"},
        "ideas": {"ideas": [{"title": "a", "description": "b", "expected_effect": "c"}] * 3},
        "content": {"title": "a", "body": "b", "hashtags": ["#x"]},
    }
    p, seen = make(ok(payloads[method]))
    call = {
        "msg": lambda: p.generate_request_message(SHOP, SHOP, ("x",)),
        "ideas": lambda: p.generate_ideas(SHOP, SHOP, ("x",), None),
        "content": lambda: p.generate_content(IDEA, SHOP, SHOP, "instagram"),
    }[method]
    call()
    raw = json.dumps(json.loads(seen[0].content)["output_config"])
    assert "minItems" not in raw and "maxItems" not in raw
    assert raw.count('"type": "object"') == raw.count('"additionalProperties": false')


def test_per_request_timeout_equals_timeout_s():
    p, seen = make(ok({"draft": "hi"}))
    p.generate_request_message(SHOP, SHOP, ("x",), timeout_s=3.5)
    assert seen[0].extensions["timeout"] == {"connect": 3.5, "read": 3.5, "write": 3.5, "pool": 3.5}


def test_parse_ideas_and_content():
    ideas = {"ideas": [{"title": f"t{i}", "description": "d", "expected_effect": "e"} for i in range(3)]}
    p, _ = make(ok(ideas))
    assert p.generate_ideas(SHOP, SHOP, ("x",), None) == [IdeaDraft(f"t{i}", "d", "e") for i in range(3)]
    p, _ = make(ok({"title": "T", "body": "B", "hashtags": ["#a", "#b"]}))
    assert p.generate_content(IDEA, SHOP, SHOP, "blog") == ContentDraft("T", "B", ("#a", "#b"))


def bad_cases():
    good = {"draft": "x"}
    return [
        httpx.Response(200, json=reply(good, stop="refusal")),
        httpx.Response(200, json=reply(good, stop="max_tokens")),
        httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": "."}]}),
        httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": "{not json"}]}),
        httpx.Response(200, json=reply({"other": "x"})),
        httpx.Response(200, json=reply({"draft": 5})),
    ]


@pytest.mark.parametrize("i", range(6))
def test_bad_output_raises(i):
    p, _ = make(lambda r: bad_cases()[i])
    with pytest.raises(ProviderBadOutput):
        p.generate_request_message(SHOP, SHOP, ("x",))


def test_bad_output_for_ideas_and_content():
    p, _ = make(ok({"ideas": [{"title": "a"}]}))
    with pytest.raises(ProviderBadOutput):
        p.generate_ideas(SHOP, SHOP, ("x",), None)
    p, _ = make(ok({"title": "a", "body": "b"}))
    with pytest.raises(ProviderBadOutput):
        p.generate_content(IDEA, SHOP, SHOP, "blog")
    p, _ = make(ok({"title": "a", "body": "b", "hashtags": [1]}))
    with pytest.raises(ProviderBadOutput):
        p.generate_content(IDEA, SHOP, SHOP, "blog")


@pytest.mark.parametrize(
    "status,exc",
    [
        (500, ProviderTransientError),
        (504, ProviderTransientError),
        (529, ProviderTransientError),
        (429, ProviderRateLimited),
        (402, ProviderRateLimited),
        (400, ProviderRejected),
        (401, ProviderRejected),
        (403, ProviderRejected),
        (404, ProviderRejected),
        (503, ProviderRejected),
    ],
)
def test_status_mapping(status, exc):
    body = {"type": "error", "error": {"type": "some_error", "message": "echo PROMPTTEXT"}}
    p, _ = make(lambda r: httpx.Response(status, json=body))
    with pytest.raises(exc) as e:
        p.generate_request_message(SHOP, SHOP, ("x",))
    assert type(e.value) is exc
    assert str(e.value) == f"status {status} some_error"


def test_transport_errors():
    def timeout(r):
        raise httpx.ReadTimeout("slow", request=r)

    def conn(r):
        raise httpx.ConnectError(f"boom {KEY}", request=r)

    p, _ = make(timeout)
    with pytest.raises(ProviderTimeout):
        p.generate_request_message(SHOP, SHOP, ("x",))
    p, _ = make(conn)
    with pytest.raises(ProviderTransientError) as e:
        p.generate_request_message(SHOP, SHOP, ("x",))
    assert KEY not in str(e.value) and e.value.__cause__ is None


def test_key_prompt_and_response_never_leak(caplog):
    resp_text = "RESPONSE-SENTINEL"
    p, _ = make(lambda r: httpx.Response(400, json={"error": {"type": "invalid_request_error", "message": resp_text}}))
    with caplog.at_level(logging.DEBUG), pytest.raises(ProviderRejected) as e:
        p.generate_request_message(ShopSummary("PROMPT-SENTINEL", "Mapo", "20s", (), ()), SHOP, ("x",))
    for text in (str(e.value), repr(e.value), repr(p), caplog.text):
        assert KEY not in text and resp_text not in text and "PROMPT-SENTINEL" not in text
