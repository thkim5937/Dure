"""Contract tests: every CollabRequestRepository implementation must pass these.

To cover a new implementation (e.g. database-backed), add its factory to FACTORIES.
"""

from datetime import UTC, datetime

import pytest

from app.domain.collab_request import (
    CollabType,
    RequestSource,
    RequestStatus,
    accept,
    cancel,
    create_request,
)
from app.domain.repositories import AlreadyExists, NotFoundInRepository
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository

FACTORIES = [InMemoryCollabRequestRepository]


@pytest.fixture(params=FACTORIES, ids=lambda f: f.__name__)
def repo(request):
    return request.param()


# M1-04: reshaped to contract v0.3.0 / DB values (D-11)
def req(id, sender=1, receiver=2, source=RequestSource.PROFILE, post_id=None):
    return create_request(id, sender, receiver, source, [CollabType.OTHER], post_id=post_id)


def test_add_then_get(repo):
    r = req(1)
    repo.add(r)
    assert repo.get(1) == r


def test_get_unknown_returns_none(repo):
    assert repo.get(999) is None


def test_add_duplicate_id_raises(repo):
    repo.add(req(1))
    with pytest.raises(AlreadyExists):
        repo.add(req(1, sender=3))


def test_update_replaces_stored_request(repo):
    r = req(1)
    repo.add(r)
    accepted = accept(r, 2, datetime(2026, 1, 1, tzinfo=UTC))
    repo.update(accepted)
    assert repo.get(1) == accepted
    assert repo.get(1).status == RequestStatus.ACCEPTED


def test_update_persists_cancelled_with_responded_at(repo):
    r = req(1)
    repo.add(r)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    repo.update(cancel(r, 1, now))
    stored = repo.get(1)
    assert stored.status == RequestStatus.CANCELLED
    assert stored.responded_at == now


def test_update_unknown_raises(repo):
    with pytest.raises(NotFoundInRepository):
        repo.update(req(999))


def test_list_sent_and_received_filter_in_insertion_order(repo):
    a_to_b = req(1, 1, 2)
    c_to_a = req(2, 3, 1)
    a_to_c = req(3, 1, 3)
    b_to_c = req(4, 2, 3)
    for r in (a_to_b, c_to_a, a_to_c, b_to_c):
        repo.add(r)
    assert repo.list_sent(1) == [a_to_b, a_to_c]
    assert repo.list_received(3) == [a_to_c, b_to_c]
    assert repo.list_sent(99) == []
    assert repo.list_received(99) == []


@pytest.mark.parametrize("source", list(RequestSource))
def test_all_sources_round_trip(repo, source):
    r = req(1, source=source, post_id=10 if source == RequestSource.COLLAB_POST else None)
    repo.add(r)
    assert repo.get(1) == r


def test_get_by_integer_id_returns_stored_request(repo):
    r = req(42)
    repo.add(r)
    assert repo.get(42) == r
    assert repo.get(43) is None


def test_get_pending_between_finds_both_directions(repo):
    r = req(1, 1, 2)
    repo.add(r)
    assert repo.get_pending_between(1, 2) == r
    assert repo.get_pending_between(2, 1) == r


def test_get_pending_between_ignores_non_pending(repo):
    r = req(1, 1, 2)
    repo.add(r)
    repo.update(accept(r, 2, datetime(2026, 1, 1, tzinfo=UTC)))
    assert repo.get_pending_between(1, 2) is None


def test_get_pending_between_none_when_absent_or_other_pair(repo):
    assert repo.get_pending_between(1, 2) is None
    repo.add(req(1, 1, 3))
    assert repo.get_pending_between(1, 2) is None


def test_find_project_id_for_accepted_request(repo):
    r = req(1)
    repo.add(r)
    repo.update(accept(r, 2, datetime(2026, 1, 1, tzinfo=UTC)))
    project_id = repo.find_project_id(1)
    assert isinstance(project_id, int) and project_id >= 1


def test_find_project_id_none_for_pending_or_unknown_request(repo):
    repo.add(req(1))
    assert repo.find_project_id(1) is None
    assert repo.find_project_id(999) is None


def test_each_accepted_request_gets_its_own_project(repo):
    for i, receiver in ((1, 2), (2, 3)):
        r = req(i, 1, receiver)
        repo.add(r)
        repo.update(accept(r, receiver, datetime(2026, 1, 1, tzinfo=UTC)))
    assert repo.find_project_id(1) != repo.find_project_id(2)
