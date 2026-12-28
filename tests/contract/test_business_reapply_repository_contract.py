"""Contract tests for BusinessRegistrationRepository.reapply (E-04), memory and Supabase rpc. Data is fictional."""

import json
from datetime import date

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.business_registration import DuplicateBusinessNumber, NewBusinessApplication
from app.domain.repositories import BusinessAccess
from app.infra.memory.business_registration_repository import InMemoryBusinessRegistrationRepository
from app.infra.supabase.business_registration_repository import (
    SupabaseBusinessRegistrationRepository,
)
from app.infra.supabase_rest import SupabaseRestClient

U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"


class FakeRpc:
    """Mimics nook_reapply_business behind PostgREST over {id: (owner, status, number)}."""

    def __init__(self):
        self.rows: dict[int, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.override: httpx.Response | None = None

    def handle(self, req: httpx.Request) -> httpx.Response:
        fn = req.url.path.rsplit("/", 1)[-1]
        args = json.loads(req.content)
        self.calls.append((fn, args))
        if self.override is not None:
            return self.override
        assert fn == "nook_reapply_business"
        assert set(args) == {
            "p_business_id", "p_owner_id", "p_business_number", "p_representative_name", "p_opening_date",
        }  # fmt: skip
        row = self.rows.get(args["p_business_id"])
        if row is None:
            return httpx.Response(200, json={"result": "not_found"})
        if row[0] != args["p_owner_id"]:
            return httpx.Response(200, json={"result": "forbidden"})
        if row[1] != "rejected":
            return httpx.Response(200, json={"result": "invalid_state"})
        if any(
            r[2] == args["p_business_number"] and i != args["p_business_id"]
            for i, r in self.rows.items()
        ):
            return httpx.Response(409, json=_unique("business_profiles_business_number_key"))
        row[1], row[2] = "pending", args["p_business_number"]
        return httpx.Response(200, json={"result": "ok"})


def _unique(constraint):
    return {
        "code": "23505",
        "message": f'duplicate key value violates unique constraint "{constraint}"',
        "details": "Key (x)=(y) already exists.",
    }


class Harness:
    def __init__(self, repo, fake=None):
        self.repo, self.fake = repo, fake

    def seed(self, business_id, owner, status, number):
        if self.fake:
            self.fake.rows[business_id] = [owner, status, number]
        else:
            self.repo._businesses[business_id] = BusinessAccess(owner, status)
            self.repo._numbers[number] = business_id

    def status(self, business_id):
        if self.fake:
            return self.fake.rows[business_id][1]
        return self.repo.get_business_access(business_id).verification_status


def memory():
    return Harness(InMemoryBusinessRegistrationRepository())


def rest():
    fake = FakeRpc()
    client = SupabaseRestClient(
        "https://x.test/rest/v1",
        SecretStr("sb_secret_dummy"),
        transport=httpx.MockTransport(fake.handle),
    )
    return Harness(SupabaseBusinessRegistrationRepository(client), fake)


@pytest.fixture(params=[memory, rest], ids=lambda f: f.__name__)
def h(request):
    h = request.param()
    h.seed(1, U1, "rejected", "1111111111")
    h.seed(2, U2, "rejected", "2222222222")
    h.seed(3, U1, "pending", "3333333333")
    return h


def reapply(h, business_id=1, owner=U1, number="4444444444"):
    return h.repo.reapply(business_id, owner, number, "Fictional Owner", None)


def test_ok_makes_pending(h):
    assert reapply(h) == "ok"
    assert h.status(1) == "pending"


def test_not_found_forbidden_invalid_state(h):
    assert reapply(h, 999) == "not_found"
    assert reapply(h, 2) == "forbidden"
    assert reapply(h, 3) == "invalid_state"
    assert h.status(2) == "rejected" and h.status(3) == "pending"


def test_duplicate_number_of_another_business(h):
    with pytest.raises(DuplicateBusinessNumber) as exc:
        reapply(h, number="2222222222")
    assert exc.value.__suppress_context__ and exc.value.__cause__ is None
    assert h.status(1) == "rejected"


def test_own_old_number_is_allowed(h):
    assert reapply(h, number="1111111111") == "ok"


def test_old_number_is_freed_for_others(h):
    assert reapply(h) == "ok"
    assert reapply(h, 2, U2, "1111111111") == "ok"


def test_register_after_reapply_sees_new_number(h):
    if h.fake:
        pytest.skip("memory number bookkeeping only")
    reapply(h)
    with pytest.raises(DuplicateBusinessNumber):
        h.repo.register(U2, NewBusinessApplication("4444444444", "x", "x", "cafe"))


# --- Supabase adapter only ---


def test_rest_sends_the_documented_arguments():
    h = rest()
    h.seed(1, U1, "rejected", "1111111111")
    h.repo.reapply(1, U1, "4444444444", "Fictional Owner", date(2024, 3, 1))
    h.repo.reapply(1, U1, "4444444444", "Fictional Owner", None)
    assert h.fake.calls[0] == (
        "nook_reapply_business",
        {
            "p_business_id": 1,
            "p_owner_id": U1,
            "p_business_number": "4444444444",
            "p_representative_name": "Fictional Owner",
            "p_opening_date": "2024-03-01",
        },
    )
    assert h.fake.calls[1][1]["p_opening_date"] is None


@pytest.mark.parametrize(
    "constraint", ["nook_business_number_unique", "business_profiles_business_number_key"]
)
def test_rest_both_number_constraints_are_duplicates(constraint):
    h = rest()
    h.fake.override = httpx.Response(409, json=_unique(constraint))
    with pytest.raises(DuplicateBusinessNumber):
        reapply(h)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(409, json=_unique("business_verifications_pkey")),
        httpx.Response(409, json={"code": "23505", "message": "duplicate key"}),
        httpx.Response(500, json={"code": "XX000", "message": "boom"}),
        httpx.Response(200, json={"result": "maybe"}),
        httpx.Response(200, json={}),
        httpx.Response(200, json="ok"),
        httpx.Response(200, json=True),
        httpx.Response(200, json=[{"result": "ok"}]),
        httpx.Response(200, content=b""),
    ],
)
def test_rest_other_responses_are_internal_error(response):
    h = rest()
    h.fake.override = response
    with pytest.raises(AppError) as exc:
        reapply(h)
    assert exc.value.code == ErrorCode.INTERNAL_ERROR
