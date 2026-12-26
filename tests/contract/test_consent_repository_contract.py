"""Contract tests: every ConsentRepository implementation must pass these.

To cover a new implementation, add a harness factory to FACTORIES.
"""

import json
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr

from app.domain.consents import ConsentItem, ConsentType
from app.infra.memory.consent_repository import InMemoryConsentRepository
from app.infra.supabase.consent_repository import SupabaseConsentRepository

UID = "11111111-1111-4111-8111-111111111111"
T0 = datetime(2026, 12, 26, 8, 0, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class FakeGoTrue:
    """GET and PUT /admin/users/{id}; PUT merges app_metadata key by key like GoTrue."""

    def __init__(self):
        self.users: dict[str, dict] = {}
        self.calls: list[httpx.Request] = []

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        uid = re.fullmatch(r"/auth/v1/admin/users/([0-9a-f-]+)", req.url.path).group(1)
        user = self.users.setdefault(uid, {"id": uid, "app_metadata": {}})
        if req.method == "PUT":
            user["app_metadata"].update(json.loads(req.content)["app_metadata"])
        return httpx.Response(200, json=user)


class Harness:
    def __init__(self, repo, seed, read, clock):
        self.repo, self._seed, self._read, self.clock = repo, seed, read, clock

    def seed(self, meta):
        self._seed(UID, meta)

    def metadata(self):
        return self._read(UID)


def memory():
    clock = Clock()
    repo = InMemoryConsentRepository(clock)
    return Harness(repo, repo.metadata.__setitem__, lambda uid: repo.metadata.get(uid, {}), clock)


def rest():
    clock, fake = Clock(), FakeGoTrue()
    repo = SupabaseConsentRepository(
        "https://x.test/auth/v1",
        SecretStr("sb_secret_dummy"),
        clock,
        transport=httpx.MockTransport(fake.handle),
    )

    def seed(uid, meta):
        fake.users[uid] = {"id": uid, "app_metadata": meta}

    return Harness(repo, seed, lambda uid: fake.users.get(uid, {"app_metadata": {}})["app_metadata"], clock)


FACTORIES = [memory, rest]


@pytest.fixture(params=FACTORIES, ids=lambda f: f.__name__)
def h(request):
    return request.param()


def item(t, accepted=True, version="1"):
    return ConsentItem(ConsentType(t), accepted, version)


def test_records_all_four_types_with_server_time(h):
    types = [t.value for t in ConsentType]
    got = h.repo.record(UID, [item(t) for t in types])
    assert [(r.type.value, r.accepted, r.version, r.recorded_at) for r in got] == [
        (t, True, "1", T0) for t in types
    ]
    assert h.metadata()["consents"] == {
        t: {"accepted": True, "version": "1", "recorded_at": "2026-12-26T08:00:00Z"} for t in types
    }


def test_other_app_metadata_and_earlier_consents_survive(h):
    h.seed(
        {
            "provider": "email",
            "role_hint": {"a": 1},
            "consents": {"ai_external_transfer": True, "terms_of_service": {"x": 1}},
        }
    )
    h.repo.record(UID, [item("privacy_policy")])
    meta = h.metadata()
    assert meta["provider"] == "email" and meta["role_hint"] == {"a": 1}
    assert meta["consents"]["ai_external_transfer"] is True  # legacy value untouched
    assert meta["consents"]["terms_of_service"] == {"x": 1}
    assert meta["consents"]["privacy_policy"]["version"] == "1"


def test_same_type_and_version_again_keeps_original_time(h):
    first = h.repo.record(UID, [item("terms_of_service")])
    h.clock.now = T0 + timedelta(hours=1)
    again = h.repo.record(UID, [item("terms_of_service")])
    assert again[0].recorded_at == first[0].recorded_at == T0
    assert h.metadata()["consents"]["terms_of_service"]["recorded_at"] == "2026-12-26T08:00:00Z"


def test_new_version_or_changed_answer_gets_new_time(h):
    h.repo.record(UID, [item("terms_of_service", version="1")])
    h.clock.now = T0 + timedelta(hours=1)
    got = h.repo.record(UID, [item("terms_of_service", version="2"), item("phone_collection", False)])
    assert [r.recorded_at for r in got] == [h.clock.now, h.clock.now]
    h.clock.now = T0 + timedelta(hours=2)
    assert h.repo.record(UID, [item("terms_of_service", False, "2")])[0].recorded_at == h.clock.now


def test_legacy_true_is_replaced_with_a_record(h):
    h.seed({"consents": {"ai_external_transfer": True}})
    got = h.repo.record(UID, [item("ai_external_transfer")])
    assert got[0].recorded_at == T0
    assert h.metadata()["consents"]["ai_external_transfer"]["accepted"] is True
