"""Contract: memory and Supabase REST adapters give identical guard outcomes (TRD 3.2, D-73)."""

import uuid

import httpx
import pytest
from pydantic import SecretStr

from app.api.deps import require_verified_business
from app.core.errors import AppError, ErrorCode
from app.domain.auth import AuthenticatedOwner
from app.domain.repositories import BusinessAccess
from app.infra.memory.business_access import InMemoryBusinessAccess
from app.infra.memory.business_ownership import InMemoryBusinessOwnership
from app.infra.supabase.business_ownership import SupabaseBusinessOwnership
from app.infra.supabase_rest import SupabaseRestClient

A, B = str(uuid.UUID(int=101)), str(uuid.UUID(int=102))
# id -> (owner, status): 1 verified/A, 2 unverified/A, 3 verified/B
SEED = {1: (A, "verified"), 2: (A, "pending"), 3: (B, "verified")}


def memory():
    access = InMemoryBusinessAccess({i: BusinessAccess(o, s) for i, (o, s) in SEED.items()})
    owner = InMemoryBusinessOwnership({})
    for i, (o, _) in SEED.items():
        owner.grant(o, i)
    return access, owner


def rest():
    rows = [{"id": i, "owner_id": o, "verification_status": s} for i, (o, s) in SEED.items()]

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/rest/v1/business_profiles"
        want = req.url.params["id"].removeprefix("eq.")
        return httpx.Response(200, json=[r for r in rows if str(r["id"]) == want])

    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("k"), transport=httpx.MockTransport(handler)
    )
    adapter = SupabaseBusinessOwnership(client)
    return adapter, adapter


@pytest.fixture(params=[memory, rest], ids=["memory", "rest"])
def pair(request):
    return request.param()


def outcome(reader, user, business_id):
    try:
        require_verified_business(reader, AuthenticatedOwner(user, None), business_id)
    except AppError as e:
        return e.code
    return "ok"


@pytest.mark.parametrize(
    "user,business_id,expected",
    [
        (A, 1, "ok"),  # owner + verified
        (A, 2, ErrorCode.BUSINESS_NOT_VERIFIED),  # owner + unverified
        (A, 3, ErrorCode.AUTH_FORBIDDEN),  # non-owner
        (A, 99, ErrorCode.NOT_FOUND),  # unknown business
        (B, 2, ErrorCode.AUTH_FORBIDDEN),  # non-owner beats unverified (D-73 order)
    ],
)
def test_guard_outcome(pair, user, business_id, expected):
    assert outcome(pair[0], user, business_id) == expected


def test_get_business_access(pair):
    assert pair[0].get_business_access(2) == BusinessAccess(A, "pending")
    assert pair[0].get_business_access(99) is None


@pytest.mark.parametrize(
    "user,business_id,expected",
    [(A, 1, True), (A, 2, True), (A, 3, False), (A, 99, False), ("not-a-uuid", 1, False)],
)
def test_owns(pair, user, business_id, expected):
    assert pair[1].owns(user, business_id) is expected


def test_rest_request_shape():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=[])

    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("k"), transport=httpx.MockTransport(handler))
    SupabaseBusinessOwnership(client).get_business_access(1)
    req = seen[0]
    assert req.method == "GET" and req.url.path == "/rest/v1/business_profiles"
    assert dict(req.url.params) == {"select": "id,owner_id,verification_status", "id": "eq.1", "limit": "1"}
