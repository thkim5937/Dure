"""Contract tests: every AdminVerificationRepository implementation must pass these.

To cover a new implementation, add a harness factory to FACTORIES. Data is fictional.
"""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.admin_verification import DecisionInvalidState, DecisionNotFound, DecisionOk
from app.infra.memory.admin_verification_repository import InMemoryAdminVerificationRepository
from app.infra.supabase.admin_verification_repository import SupabaseAdminVerificationRepository
from app.infra.supabase_rest import SupabaseRestClient

STAFF = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
T0 = datetime(2026, 12, 25, 9, 0, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 28, 9, 30, 0, tzinfo=UTC)


class FakePostgrest:
    """Mimics staff_accounts, business_profiles, business_verifications and the decide rpc."""

    def __init__(self):
        self.staff = {STAFF}
        self.profiles: dict[int, dict] = {}
        self.verifications: list[dict] = []
        self.requests: list[tuple[str, str, dict, bytes]] = []
        self.override: httpx.Response | None = None

    def handle(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path.removeprefix("/rest/v1/")
        params = dict(req.url.params)
        self.requests.append((req.method, path, params, req.content))
        if self.override is not None:
            return self.override
        if path == "staff_accounts":
            uid = params["user_id"].removeprefix("eq.")
            return httpx.Response(200, json=[{"user_id": uid}] if uid in self.staff else [])
        if path == "business_profiles":
            assert params["verification_status"] == "eq.pending"
            rows = [
                {k: p[k] for k in ("id", "business_name", "business_number", "representative_name")}
                for p in self.profiles.values()
                if p["verification_status"] == "pending"
            ]
            return httpx.Response(200, json=rows)
        if path == "business_verifications":
            ids = {int(i) for i in params["business_id"].removeprefix("in.(").removesuffix(")").split(",")}
            keys = ("business_id", "attempt_no", "applied_at", "decision")
            return httpx.Response(200, json=[{k: v[k] for k in keys} for v in self.verifications if v["business_id"] in ids])
        assert path == "rpc/nook_decide_business_verification"
        args = json.loads(req.content)
        profile = self.profiles.get(args["p_business_id"])
        if profile is None:
            return httpx.Response(200, json={"result": "not_found"})
        open_rows = [v for v in self.verifications if v["business_id"] == profile["id"] and v["decision"] is None]
        if profile["verification_status"] != "pending" or not open_rows:
            return httpx.Response(200, json={"result": "invalid_state"})
        max(open_rows, key=lambda v: v["attempt_no"])["decision"] = args["p_decision"]
        profile["verification_status"] = "verified" if args["p_decision"] == "approved" else "rejected"
        return httpx.Response(200, json={"result": "ok", "decided_at": NOW.isoformat()})


class Harness:
    def __init__(self, repo, add, fake=None):
        self.repo, self.add, self.fake = repo, add, fake


def memory():
    repo = InMemoryAdminVerificationRepository({STAFF}, lambda: NOW)
    return Harness(repo, repo.add_business)


def rest():
    fake = FakePostgrest()

    def add(business_id, name, number, rep, applied_at, attempt_count=1, status="pending"):
        fake.profiles[business_id] = {
            "id": business_id, "business_name": name, "business_number": number,
            "representative_name": rep, "verification_status": status,
        }  # fmt: skip
        for n in range(1, attempt_count + 1):
            last = n == attempt_count and applied_at is not None
            fake.verifications.append(
                {
                    "business_id": business_id, "attempt_no": n,
                    "applied_at": (applied_at if last else T0 - timedelta(days=30 - n)).isoformat(),
                    "decision": None if last else "rejected",
                }
            )

    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("sb_secret_dummy"), transport=httpx.MockTransport(fake.handle)
    )
    return Harness(SupabaseAdminVerificationRepository(client), add, fake)


FACTORIES = [memory, rest]


@pytest.fixture(params=FACTORIES, ids=lambda f: f.__name__)
def h(request):
    return request.param()


def test_is_staff(h):
    assert h.repo.is_staff(STAFF) is True
    assert h.repo.is_staff(OTHER) is False
    assert h.repo.is_staff("not-a-uuid") is False


def test_list_is_oldest_first_with_business_id_tie_break(h):
    h.add(3, "Fictional C", "3333333333", "Owner C", T0)
    h.add(2, "Fictional B", "2222222222", "Owner B", T0 + timedelta(hours=1))
    h.add(1, "Fictional A", "1111111111", "Owner A", T0)
    assert [r.business_id for r in h.repo.list_pending()] == [1, 3, 2]


def test_list_fields_attempt_count_and_open_row_time(h):
    h.add(1, None, "1111111111", None, T0, attempt_count=3)
    (row,) = h.repo.list_pending()
    assert (row.business_id, row.business_name, row.business_number) == (1, None, "1111111111")
    assert (row.representative_name, row.applied_at, row.attempt_count) == ("", T0, 3)


def test_list_leaves_out_decided_and_rows_without_an_open_attempt(h):
    h.add(1, "Fictional A", "1111111111", "Owner A", T0, status="verified")
    h.add(2, "Fictional B", "2222222222", "Owner B", None, attempt_count=2)
    h.add(3, "Fictional C", "3333333333", "Owner C", T0)
    assert [r.business_id for r in h.repo.list_pending()] == [3]


def test_repr_hides_number_and_name(h):
    h.add(1, "Fictional A", "9876543210", "Zzyzx Qwertyuiop", T0)
    text = repr(h.repo.list_pending())
    assert "9876543210" not in text and "Zzyzx" not in text


def test_approve_then_second_decision_is_invalid_state(h):
    h.add(1, "Fictional A", "1111111111", "Owner A", T0)
    assert h.repo.decide(1, STAFF, "approved", None) == DecisionOk(NOW)
    assert h.repo.list_pending() == []
    assert h.repo.decide(1, STAFF, "rejected", "late") == DecisionInvalidState()


def test_reject_removes_it_from_the_list(h):
    h.add(1, "Fictional A", "1111111111", "Owner A", T0)
    assert h.repo.decide(1, STAFF, "rejected", "Name mismatch.") == DecisionOk(NOW)
    assert h.repo.list_pending() == []


def test_unknown_business_is_not_found(h):
    assert h.repo.decide(99, STAFF, "approved", None) == DecisionNotFound()


def test_business_without_an_open_attempt_is_invalid_state(h):
    h.add(1, "Fictional A", "1111111111", "Owner A", None)
    assert h.repo.decide(1, STAFF, "approved", None) == DecisionInvalidState()


# --- Supabase adapter only: wire format and unexpected responses ---


def test_rest_staff_lookup_request():
    h = rest()
    h.repo.is_staff(STAFF.upper())
    h.repo.is_staff("x' or 1=1")
    assert h.fake.requests == [("GET", "staff_accounts", {"select": "user_id", "user_id": f"eq.{STAFF}"}, b"")]


def test_rest_list_requests():
    h = rest()
    h.add(7, "Fictional A", "1111111111", "Owner A", T0, attempt_count=2)
    h.add(5, "Fictional B", "2222222222", "Owner B", T0)
    h.repo.list_pending()
    assert [(m, p, q) for m, p, q, _ in h.fake.requests] == [
        (
            "GET",
            "business_profiles",
            {"select": "id,business_name,business_number,representative_name", "verification_status": "eq.pending"},
        ),
        (
            "GET",
            "business_verifications",
            {"select": "business_id,attempt_no,applied_at,decision", "business_id": "in.(7,5)"},
        ),
    ]


def test_rest_list_without_pending_businesses_skips_the_second_query():
    h = rest()
    assert h.repo.list_pending() == []
    assert [p for _, p, _, _ in h.fake.requests] == ["business_profiles"]


@pytest.mark.parametrize("decision, reason", [("approved", None), ("rejected", "Name mismatch.")])
def test_rest_decide_request(decision, reason):
    h = rest()
    h.add(1, "Fictional A", "1111111111", "Owner A", T0)
    h.repo.decide(1, STAFF, decision, reason)
    method, path, _, content = h.fake.requests[0]
    assert (method, path) == ("POST", "rpc/nook_decide_business_verification")
    assert json.loads(content) == {
        "p_business_id": 1, "p_admin_id": STAFF, "p_decision": decision, "p_reason": reason,
    }  # fmt: skip


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={"code": "XX000", "message": "boom"}),
        httpx.Response(400, json={"code": "P0001", "message": "invalid decision"}),
        httpx.Response(200, json="ok"),
        httpx.Response(200, json=[{"result": "ok"}]),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"result": "maybe"}),
        httpx.Response(200, json={"result": "ok"}),
        httpx.Response(200, json={"result": "ok", "decided_at": 5}),
        httpx.Response(200, json={"result": "ok", "decided_at": "yesterday"}),
        httpx.Response(200, json={"result": "ok", "decided_at": "2026-12-28T09:30:00"}),  # no timezone
        httpx.Response(200, content=b""),
    ],
)
def test_rest_unexpected_decide_response_is_internal_error(response):
    h = rest()
    h.fake.override = response
    with pytest.raises(AppError) as exc:
        h.repo.decide(1, STAFF, "approved", None)
    assert exc.value.code == ErrorCode.INTERNAL_ERROR


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"id": 1}),
        httpx.Response(200, json=[1]),
        httpx.Response(500, json={"code": "XX000"}),
    ],
)
def test_rest_unexpected_list_and_staff_responses_are_internal_error(response):
    h = rest()
    h.fake.override = response
    for call in (h.repo.list_pending, lambda: h.repo.is_staff(STAFF)):
        with pytest.raises(AppError) as exc:
            call()
        assert exc.value.code == ErrorCode.INTERNAL_ERROR


def test_rest_malformed_rows_are_internal_error():
    h = rest()
    h.add(1, "Fictional A", "1111111111", "Owner A", T0)
    h.fake.verifications[0]["applied_at"] = "soon"
    with pytest.raises(AppError) as exc:
        h.repo.list_pending()
    assert exc.value.code == ErrorCode.INTERNAL_ERROR
