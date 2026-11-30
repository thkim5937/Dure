"""Anthropic Messages API provider over httpx (TRD 7.1). Prompt text, response text and the key are never logged
or put into exception messages: only the status code and Anthropic's error.type."""

import json
from typing import Any

import httpx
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
from app.domain.ai_gateway import sanitize_free_text

_VERSION = "2026-10-21"
_SYSTEM = "당신은 동네 가게 사장님들의 협업을 돕는 도우미입니다. 따뜻하고 간결한 한국어로, 지정된 JSON 형식으로만 답하세요."

_STR = {"type": "string"}


def _obj(**props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_MESSAGE_SCHEMA = _obj(draft=_STR)
_IDEA_ITEM = _obj(title=_STR, description=_STR, expected_effect=_STR)
_IDEAS_SCHEMA = _obj(ideas={"type": "array", "items": _IDEA_ITEM})
_CONTENT_SCHEMA = _obj(title=_STR, body=_STR, hashtags={"type": "array", "items": _STR})


class AnthropicAIProvider:
    def __init__(
        self,
        api_key: SecretStr,
        model: str,
        workspace_id: str | None = None,
        base_url: str = "https://api.anthropic.com",
        transport: httpx.BaseTransport | None = None,
    ):
        self._api_key, self._model, self._workspace_id = api_key, model, workspace_id
        self._url = base_url.rstrip("/") + "/v1/messages"
        self._client = httpx.Client(transport=transport)

    def __repr__(self) -> str:
        return f"AnthropicAIProvider(model={self._model!r})"

    def generate_request_message(
        self,
        sender: ShopSummary,
        receiver: ShopSummary,
        collaboration_types: tuple[str, ...],
        *,
        timeout_s: float = 7.0,
    ) -> str:
        prompt = (
            "보내는 가게가 받는 가게에 보낼 협업 제안 메시지를 3~4문장으로 써 주세요. 가게 이름은 쓰지 마세요.\n"
            f"보내는 가게: {_describe(sender)}\n받는 가게: {_describe(receiver)}\n"
            f"협업 유형: {', '.join(collaboration_types)}. draft 필드에 메시지만 담으세요."
        )
        data = self._call(prompt, _MESSAGE_SCHEMA, timeout_s)
        return _str(data, "draft")

    def generate_ideas(
        self,
        sender: ShopSummary,
        receiver: ShopSummary,
        collaboration_types: tuple[str, ...],
        message: str | None,
        *,
        timeout_s: float = 7.0,
    ) -> list[IdeaDraft]:
        prompt = (
            "두 가게가 함께 할 수 있는 협업 아이디어를 정확히 3개 제안해 주세요. 가게 이름은 쓰지 마세요.\n"
            f"보내는 가게: {_describe(sender)}\n받는 가게: {_describe(receiver)}\n"
            f"협업 유형: {', '.join(collaboration_types)}.\n"
        )
        if message is not None:
            prompt += f"요청 메시지: {sanitize_free_text(message)}\n"
        prompt += "각 아이디어는 title, description, expected_effect를 가집니다."
        items = self._call(prompt, _IDEAS_SCHEMA, timeout_s).get("ideas")
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ProviderBadOutput("bad shape: ideas")
        return [IdeaDraft(_str(i, "title"), _str(i, "description"), _str(i, "expected_effect")) for i in items]

    def generate_content(
        self, idea: IdeaDraft, sender: ShopSummary, receiver: ShopSummary, format: str, *, timeout_s: float = 7.0
    ) -> ContentDraft:
        prompt = (
            f"다음 협업 아이디어로 '{sanitize_free_text(format)}' 형식의 홍보 콘텐츠를 써 주세요. 가게 이름은 쓰지 마세요.\n"
            f"보내는 가게: {_describe(sender)}\n받는 가게: {_describe(receiver)}\n"
            f"제목: {sanitize_free_text(idea.title)}\n설명: {sanitize_free_text(idea.description)}\n"
            f"기대 효과: {sanitize_free_text(idea.expected_effect)}\n"
            "title, body, hashtags(해시태그 목록)를 채우세요."
        )
        data = self._call(prompt, _CONTENT_SCHEMA, timeout_s)
        tags = data.get("hashtags")
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ProviderBadOutput("bad shape: hashtags")
        return ContentDraft(_str(data, "title"), _str(data, "body"), tuple(tags))

    def _call(self, prompt: str, schema: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "anthropic-version": _VERSION,
            "content-type": "application/json",
        }
        if self._workspace_id:
            headers["anthropic-workspace-id"] = self._workspace_id
        body = {
            "model": self._model,
            "max_tokens": 1024,
            "system": _SYSTEM,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}},
        }
        try:
            resp = self._client.post(self._url, headers=headers, json=body, timeout=httpx.Timeout(timeout_s))
        except httpx.TimeoutException:
            raise ProviderTimeout("request timed out") from None
        except httpx.TransportError as e:
            raise ProviderTransientError(f"transport error: {type(e).__name__}") from None
        if not resp.is_success:
            _raise_for_status(resp)
        return _parse(resp)


def _describe(s: ShopSummary) -> str:
    parts = [
        f"업종 {s.category}",
        f"지역 {s.district}",
        f"주요 고객 {s.target_customers}",
        f"분위기 {', '.join(s.mood_tags)}",
        f"붐비는 시간 {', '.join(s.hot_times)}",
    ]
    if s.intro:
        parts.append(f"소개 {s.intro}")
    return sanitize_free_text("; ".join(parts), max_len=600)


def _str(d: dict[str, Any], key: str) -> str:
    v = d.get(key)
    if not isinstance(v, str):
        raise ProviderBadOutput(f"bad shape: {key}")
    return v


def _error_type(resp: httpx.Response) -> str:
    try:
        t = resp.json()["error"]["type"]
    except Exception:  # noqa: BLE001 - any unreadable error body just means "unknown"
        return "unknown"
    return t if isinstance(t, str) and t.replace("_", "").isalnum() else "unknown"


def _raise_for_status(resp: httpx.Response) -> None:
    msg = f"status {resp.status_code} {_error_type(resp)}"
    if resp.status_code in (500, 504, 529):
        raise ProviderTransientError(msg)
    if resp.status_code in (429, 402):
        raise ProviderRateLimited(msg)
    raise ProviderRejected(msg)


def _parse(resp: httpx.Response) -> dict[str, Any]:
    try:
        payload = resp.json()
        if payload.get("stop_reason") in ("refusal", "max_tokens"):
            raise ProviderBadOutput(f"stop_reason {payload['stop_reason']}")
        text = next(b["text"] for b in payload["content"] if b.get("type") == "text")
        data = json.loads(text)
    except ProviderBadOutput:
        raise
    except Exception:  # noqa: BLE001 - malformed envelope, no text block, or invalid JSON
        raise ProviderBadOutput("unparseable output") from None
    if not isinstance(data, dict):
        raise ProviderBadOutput("bad shape: root")
    return data
