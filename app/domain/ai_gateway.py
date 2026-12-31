"""Shared rules for every AI feature (TRD 7.1, PRD 6.5.1). Pure domain: no web or vendor imports."""

import logging
import re
from collections.abc import Callable
from datetime import date
from typing import Any, Protocol

from app.domain.ai import (
    AILimitExceeded,
    AIOutputInvalid,
    AITimeout,
    AIUnavailable,
    ContentDraft,
    IdeaDraft,
    ProviderBadOutput,
    ProviderRateLimited,
    ProviderRejected,
    ProviderTimeout,
    ProviderTransientError,
)
from app.domain.collab_request_service import Clock

ATTEMPT_TIMEOUT_S = 7.0
TOTAL_BUDGET_S = 15.0

PHONE_MASK, EMAIL_MASK, URL_MASK = "[전화번호]", "[이메일]", "[링크]"
_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+82[-\s.]?)?0?1[016789][-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)")


def sanitize_free_text(text: str, max_len: int = 200) -> str:
    # URLs first (they may contain digits/@), then emails, then phones
    text = _URL.sub(URL_MASK, text)
    text = _EMAIL.sub(EMAIL_MASK, text)
    text = _PHONE.sub(PHONE_MASK, text)
    return text[:max_len]


class CallLimiter(Protocol):
    def check_and_count(self, user_id: Any) -> None:
        """Count one call for today (UTC) or raise AILimitExceeded."""
        ...


class DailyCallLimiter:
    """In-memory count per (user, UTC date). ponytail: old dates are never evicted; fine for a demo process."""

    def __init__(self, limit: int, clock: Clock):
        self._limit, self._clock = limit, clock
        self._counts: dict[tuple[Any, date], int] = {}

    def check_and_count(self, user_id: Any) -> None:
        key = (user_id, self._clock().date())
        used = self._counts.get(key, 0)
        if used >= self._limit:
            raise AILimitExceeded(self._limit)
        self._counts[key] = used + 1


class AIGateway:
    def __init__(
        self,
        limiter: CallLimiter,
        monotonic: Callable[[], float],
        logger: logging.Logger | None = None,
    ):
        self._limiter, self._monotonic = limiter, monotonic
        self._log = logger or logging.getLogger("app.ai")

    def call[T](
        self,
        user_id: Any,
        op_name: str,
        fn: Callable[[float], T],
        validate: Callable[[T], bool],
        input_chars: int,
    ) -> T:
        self._limiter.check_and_count(user_id)  # once per call, not per retry
        start = self._monotonic()
        attempts, output_chars, outcome = 0, 0, "error"
        try:
            timeout_s = ATTEMPT_TIMEOUT_S
            while True:
                attempts += 1
                try:
                    result = fn(timeout_s)
                    break
                except (ProviderRateLimited, ProviderRejected):
                    raise AIUnavailable from None
                except ProviderBadOutput:
                    raise AIOutputInvalid(op_name, "ProviderBadOutput") from None
                except (ProviderTimeout, ProviderTransientError) as e:
                    remaining = TOTAL_BUDGET_S - (self._monotonic() - start)
                    if remaining < 0:
                        raise AITimeout from None
                    if attempts >= 2 or remaining == 0:
                        raise (AITimeout if isinstance(e, ProviderTimeout) else AIUnavailable)() from None
                    timeout_s = min(ATTEMPT_TIMEOUT_S, remaining)
            if self._monotonic() - start > TOTAL_BUDGET_S:
                raise AITimeout
            try:
                ok = validate(result)
            except Exception as e:  # noqa: BLE001 - any validator failure means invalid output
                raise AIOutputInvalid(op_name, type(e).__name__) from None
            if not ok:
                raise AIOutputInvalid(op_name, "ValidationFailed")
            output_chars = _chars(result)
            outcome = "success"
            return result
        except AITimeout:
            outcome = "timeout"
            raise
        except AIUnavailable:
            outcome = "unavailable"
            raise
        except AIOutputInvalid:
            outcome = "invalid_output"
            raise
        finally:
            self._log.info(
                "ai call",
                extra={
                    "op_name": op_name,
                    "input_chars": input_chars,
                    "output_chars": output_chars,
                    "latency_ms": int((self._monotonic() - start) * 1000),
                    "attempts": attempts,
                    "outcome": outcome,
                },
            )


def _chars(result: Any) -> int:
    """Length only; the text itself is never kept."""
    if isinstance(result, str):
        return len(result)
    items = result if isinstance(result, list) else [result]
    total = 0
    for item in items:
        for v in vars(item).values():
            total += sum(len(x) for x in v) if isinstance(v, tuple) else len(v)
    return total


def validate_request_message(r: object) -> bool:
    return isinstance(r, str) and bool(r.strip())


def validate_ideas(r: object) -> bool:
    return (
        isinstance(r, list)
        and len(r) == 3
        and all(
            isinstance(i, IdeaDraft)
            and all(isinstance(v, str) and v.strip() for v in (i.title, i.description, i.expected_effect))
            for i in r
        )
    )


def validate_content(r: object) -> bool:
    return (
        isinstance(r, ContentDraft)
        and bool(r.title.strip())
        and bool(r.body.strip())
        and isinstance(r.hashtags, tuple)
        and all(isinstance(h, str) for h in r.hashtags)
    )
