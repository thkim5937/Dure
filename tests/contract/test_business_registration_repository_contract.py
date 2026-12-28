"""Contract tests: every BusinessRegistrationRepository implementation must pass these.

To cover a new implementation, add a harness factory to FACTORIES. Data is fictional.
"""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.business_registration import DuplicateBusinessNumber, NewBusinessApplication
from app.infra.memory.business_registration_repository import InMemoryBusinessRegistrationRepository
from app.infra.supabase.business_registration_repository import (
    SupabaseBusinessRegistrationRepository,
)
from app.infra.supabase_rest import SupabaseRestClient

U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"
T0 = datetime(2026, 12, 28, 9, 0, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class FakeRpc:
    """Mimics nook_consume_verification_attempt and nook_register_business behind PostgREST."""

    def __init__(self, clock):
        self.clock = clock
        self.windows: dict[str, tuple[datetime, int]] = {}
        self.numbers: set[str] = set()
        self.next_id = 1001
        self.calls: list[tuple[str, dict]] = []
        self.override: httpx.Response | None = None

    def handle(self, req: httpx.Request) -> httpx.Response:
        fn = req.url.path.rsplit("/", 1)[-1]
        args = json.loads(req.content)
        self.calls.append((fn, args))
        if self.override is not None:
            return self.override
        if fn == "nook_consume_verification_attempt":
            now = self.clock()
            start, used = self.windows.get(args["user_id"], (now, 0))
            if now - start >= timedelta(minutes=10):
                start, used = now, 0
            ok = used < 5
            self.windows[args["user_id"]] = (start, used + ok)
            return httpx.Response(200, json=ok)
        assert fn == "nook_register_business"
        assert set(args) == {
            "p_owner_id", "p_business_number", "p_representative_name",
            "p_business_name", "p_category", "p_opening_date",
        }  # fmt: skip
        if args["p_business_number"] in self.numbers:
            return httpx.Response(409, json=_unique("business_profiles_business_number_key"))
        self.numbers.add(args["p_business_number"])
        self.next_id += 1
        return httpx.Response(200, json=self.next_id - 1)


def _unique(constraint):
    return {
        "code": "23505",
        "message": f'duplicate key value violates unique constraint "{constraint}"',
        "details": "Key (x)=(y) already exists.",
    }


class Harness:
    def __init__(self, repo, clock, fake=None):
        self.repo, self.clock, self.fake = repo, clock, fake


def memory():
    clock = Clock()
    return Harness(InMemoryBusinessRegistrationRepository(clock), clock)


def rest():
    clock = Clock()
    fake = FakeRpc(clock)
    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("sb_secret_dummy"), transport=httpx.MockTransport(fake.handle)
    )
    return Harness(SupabaseBusinessRegistrationRepository(client), clock, fake)


FACTORIES = [memory, rest]


@pytest.fixture(params=FACTORIES, ids=lambda f: f.__name__)
def h(request):
    return request.param()


def app_(number="1234567890", opening=None):
    return NewBusinessApplication(number, "Fictional Owner", "Fictional Cafe", "cafe", opening)


def test_register_returns_ids_from_1001(h):
    assert h.repo.register(U1, app_("1111111111")) == 1001
    assert h.repo.register(U2, app_("2222222222", date(2024, 3, 1))) == 1002


def test_duplicate_number_is_a_domain_error_even_for_another_user(h):
    h.repo.register(U1, app_())
    with pytest.raises(DuplicateBusinessNumber) as exc:
        h.repo.register(U2, app_())
    assert exc.value.__suppress_context__ and exc.value.__cause__ is None


def test_five_attempts_then_blocked(h):
    assert [h.repo.allow_attempt(U1) for _ in range(6)] == [True] * 5 + [False]
    assert h.repo.allow_attempt(U2) is True  # per user


def test_window_restarts_ten_minutes_after_it_began(h):
    for _ in range(5):
        h.repo.allow_attempt(U1)
    h.clock.now = T0 + timedelta(minutes=9, seconds=59)
    assert h.repo.allow_attempt(U1) is False
    h.clock.now = T0 + timedelta(minutes=10)
    assert [h.repo.allow_attempt(U1) for _ in range(6)] == [True] * 5 + [False]


def test_blocked_attempts_do_not_extend_the_window(h):
    for _ in range(5):
        h.repo.allow_attempt(U1)
    h.clock.now = T0 + timedelta(minutes=6)
    assert h.repo.allow_attempt(U1) is False
    h.clock.now = T0 + timedelta(minutes=10)
    assert h.repo.allow_attempt(U1) is True


# --- Supabase adapter only: wire format and unexpected responses ---


def test_rest_sends_the_documented_arguments():
    h = rest()
    h.repo.allow_attempt(U1)
    h.repo.register(U1, app_("1111111111", date(2024, 3, 1)))
    h.repo.register(U1, app_("2222222222"))
    assert h.fake.calls[0] == ("nook_consume_verification_attempt", {"user_id": U1})
    assert h.fake.calls[1] == (
        "nook_register_business",
        {
            "p_owner_id": U1,
            "p_business_number": "1111111111",
            "p_representative_name": "Fictional Owner",
            "p_business_name": "Fictional Cafe",
            "p_category": "cafe",
            "p_opening_date": "2024-03-01",
        },
    )
    assert h.fake.calls[2][1]["p_opening_date"] is None


@pytest.mark.parametrize("value", ["true", 1, None, [True], {"ok": True}, "false", False])
def test_rest_only_json_true_allows_an_attempt(value):
    h = rest()
    h.fake.override = httpx.Response(200, json=value)
    assert h.repo.allow_attempt(U1) is False


@pytest.mark.parametrize("nook_name", ["nook_business_number_unique", "business_profiles_business_number_key"])
def test_rest_both_number_constraints_are_duplicates(nook_name):
    h = rest()
    h.fake.override = httpx.Response(409, json=_unique(nook_name))
    with pytest.raises(DuplicateBusinessNumber):
        h.repo.register(U1, app_())


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(409, json=_unique("business_verifications_pkey")),  # other unique violation
        httpx.Response(409, json={"code": "23505", "message": "duplicate key"}),  # no constraint name
        httpx.Response(500, json={"code": "XX000", "message": "boom"}),
        httpx.Response(200, json="1001"),
        httpx.Response(200, json=True),
        httpx.Response(200, json=0),
        httpx.Response(200, json=[1001]),
        httpx.Response(200, content=b""),
    ],
)
def test_rest_other_failures_are_internal_error(response):
    h = rest()
    h.fake.override = response
    with pytest.raises(AppError) as exc:
        h.repo.register(U1, app_())
    assert exc.value.code == ErrorCode.INTERNAL_ERROR


def test_rest_other_unique_violation_hides_the_database_error():
    h = rest()
    h.fake.override = httpx.Response(409, json=_unique("business_verifications_pkey"))
    with pytest.raises(AppError) as exc:
        h.repo.register(U1, app_())
    assert exc.value.__suppress_context__ and exc.value.__cause__ is None
