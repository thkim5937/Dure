import dataclasses
import logging
from datetime import UTC, datetime, timedelta

import pytest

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
    ShopSummary,
)
from app.domain.ai_gateway import (
    AIGateway,
    DailyCallLimiter,
    sanitize_free_text,
    validate_content,
    validate_ideas,
    validate_request_message,
)
from app.infra.fake_ai import FakeAIProvider


class FakeClock:
    """Serves as both the UTC clock and the monotonic clock; time only moves when told."""

    def __init__(self):
        self.now = datetime(2026, 1, 1, 12, tzinfo=UTC)
        self.t = 0.0

    def utc(self):
        return self.now

    def mono(self):
        return self.t


def make(limit=20):
    c = FakeClock()
    return AIGateway(DailyCallLimiter(limit, c.utc), c.mono), c


def ok(_):
    return True


def scripted(c, *steps):
    """Each step is an exception to raise, a result, or (seconds_to_burn, outcome)."""
    timeouts, it = [], iter(steps)

    def fn(timeout_s):
        timeouts.append(timeout_s)
        step = next(it)
        if isinstance(step, tuple):
            c.t += step[0]
            step = step[1]
        if isinstance(step, Exception):
            raise step
        return step

    fn.timeouts = timeouts
    return fn


def call(gw, fn, validate=ok, user="u1"):
    return gw.call(user, "op", fn, validate, 5)


def test_success_returns_result_and_counts_once():
    gw, c = make()
    fn = scripted(c, "hello")
    assert call(gw, fn) == "hello"
    assert fn.timeouts == [7.0]
    assert gw._limiter._counts[("u1", c.now.date())] == 1


def test_limit_per_user_and_resets_next_utc_date():
    gw, c = make()
    for _ in range(20):
        call(gw, lambda t: "x")
    with pytest.raises(AILimitExceeded) as e:
        call(gw, lambda t: "x")
    assert e.value.limit == 20
    assert call(gw, lambda t: "x", user="u2") == "x"
    c.now += timedelta(days=1)
    assert call(gw, lambda t: "x") == "x"


def test_retry_counts_once_against_limit():
    gw, c = make(limit=1)
    call(gw, scripted(c, ProviderTimeout(), "x"))
    with pytest.raises(AILimitExceeded):
        call(gw, lambda t: "x")


def test_timeout_then_success_is_two_attempts():
    gw, c = make()
    fn = scripted(c, ProviderTimeout(), "x")
    assert call(gw, fn) == "x"
    assert len(fn.timeouts) == 2


def test_timeout_twice_is_ai_timeout():
    gw, c = make()
    fn = scripted(c, ProviderTimeout(), ProviderTimeout())
    with pytest.raises(AITimeout):
        call(gw, fn)
    assert len(fn.timeouts) == 2


def test_transient_twice_is_unavailable():
    gw, c = make()
    fn = scripted(c, ProviderTransientError(), ProviderTransientError())
    with pytest.raises(AIUnavailable):
        call(gw, fn)
    assert len(fn.timeouts) == 2


def test_rate_limited_is_unavailable_after_one_attempt():
    gw, c = make()
    fn = scripted(c, ProviderRateLimited(), "never")
    with pytest.raises(AIUnavailable):
        call(gw, fn)
    assert len(fn.timeouts) == 1


def test_elapsed_over_15s_is_timeout():
    gw, c = make()
    with pytest.raises(AITimeout):
        call(gw, scripted(c, (16.0, "late")))
    with pytest.raises(AITimeout):  # over budget on failure: no retry, timeout wins
        call(gw, scripted(c, (16.0, ProviderTransientError()), "never"))


def test_no_retry_when_budget_exhausted():
    gw, c = make()
    fn = scripted(c, (15.0, ProviderTimeout()), "never")
    with pytest.raises(AITimeout):
        call(gw, fn)
    assert len(fn.timeouts) == 1


def test_second_attempt_gets_reduced_timeout():
    gw, c = make()
    fn = scripted(c, (9.0, ProviderTimeout()), (1.0, "x"))
    call(gw, fn)
    assert fn.timeouts == [7.0, 6.0]
    gw, c = make()
    fn = scripted(c, (2.0, ProviderTransientError()), "x")
    call(gw, fn)
    assert fn.timeouts == [7.0, 7.0]


IDEA = IdeaDraft("t", "d", "e")


@pytest.mark.parametrize(
    "validator,good,bad",
    [
        (validate_request_message, "hi", ""),
        (validate_request_message, "hi", 5),
        (validate_ideas, [IDEA] * 3, [IDEA] * 2),
        (validate_ideas, [IDEA] * 3, [IDEA, IDEA, IdeaDraft("t", "", "e")]),
        (validate_content, ContentDraft("t", "b", ("#a",)), ContentDraft("", "b", ())),
        (validate_content, ContentDraft("t", "b", ("#a",)), ContentDraft("t", "b", ["#a"])),
        (validate_content, ContentDraft("t", "b", ()), ContentDraft("t", " ", ())),
    ],
)
def test_invalid_output_raises(validator, good, bad):
    gw, _ = make()
    assert call(gw, lambda t: good, validator) == good
    with pytest.raises(AIOutputInvalid) as e:
        call(gw, lambda t: bad, validator)
    assert e.value.op_name == "op"


def test_validator_exception_is_invalid_output():
    gw, _ = make()

    def boom(_):
        raise ValueError("x")

    with pytest.raises(AIOutputInvalid) as e:
        call(gw, lambda t: "x", boom)
    assert e.value.cause_type == "ValueError"


SHOP = ShopSummary("cafe", "Mapo", "20s", ("cozy",), ("evening",))


def test_fake_provider_accepts_timeout_and_validates():
    p = FakeAIProvider()
    assert validate_request_message(p.generate_request_message(SHOP, SHOP, (), timeout_s=1.0))
    ideas = p.generate_ideas(SHOP, SHOP, ("pop_up",), None, timeout_s=1.0)
    assert validate_ideas(ideas)
    assert validate_content(p.generate_content(ideas[0], SHOP, SHOP, "post", timeout_s=1.0))


def test_sanitizer_masks_and_truncates():
    out = sanitize_free_text(
        "call 010-1234-5678 or 01012345678 or +82 10 1234 5678, a.b@c.com, https://x.kr/a www.y.com"
    )
    for leaked in ("1234", "5678", "@", "x.kr", "y.com", "http"):
        assert leaked not in out
    assert out.count("[전화번호]") == 3
    assert len(sanitize_free_text("가" * 500)) == 200
    assert len(sanitize_free_text("가" * 500, max_len=10)) == 10


def test_shop_summary_has_no_identifying_fields():
    names = {f.name for f in dataclasses.fields(ShopSummary)}
    assert names == {"category", "district", "target_customers", "mood_tags", "hot_times", "intro"}
    forbidden = {"name", "phone", "email", "address", "business_number", "owner_id", "user_id"}
    assert not names & forbidden


def test_log_record_has_six_keys_and_no_text(caplog):
    gw, c = make()
    secret = "SENTINEL-SECRET-123"
    with caplog.at_level(logging.INFO, logger="app.ai"):
        call(gw, lambda t: f"reply {secret}", user=secret)
        with pytest.raises(AIUnavailable):
            call(gw, scripted(c, ProviderRateLimited()))
    recs = [r for r in caplog.records if r.name == "app.ai"]
    assert len(recs) == 2
    keys = ("op_name", "input_chars", "output_chars", "latency_ms", "attempts", "outcome")
    for r in recs:
        assert all(hasattr(r, k) for k in keys)
        assert secret not in r.getMessage() and secret not in str(r.__dict__)
    assert recs[0].outcome == "success" and recs[0].output_chars == len(f"reply {secret}")
    assert recs[1].outcome == "unavailable"


def test_rejected_is_unavailable_after_one_attempt():
    gw, c = make()
    fn = scripted(c, ProviderRejected(), "never")
    with pytest.raises(AIUnavailable):
        call(gw, fn)
    assert len(fn.timeouts) == 1


def test_bad_output_is_invalid_output_after_one_attempt():
    gw, c = make()
    fn = scripted(c, ProviderBadOutput(), "never")
    with pytest.raises(AIOutputInvalid) as e:
        call(gw, fn)
    assert (e.value.op_name, e.value.cause_type) == ("op", "ProviderBadOutput")
    assert len(fn.timeouts) == 1
