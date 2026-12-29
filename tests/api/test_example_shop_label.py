"""L4-05: seed shops (ids 101-110) are labelled is_example in E-10/E-11."""

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.domain.example_shop import is_example_shop
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.recommendation_snapshot_repository import (
    InMemoryRecommendationSnapshotRepository,
)
from app.main import app
from tests.api.test_recommendations_create import HDR, OWNER, URL, Auth


@pytest.mark.parametrize(("business_id", "expected"), [(100, False), (101, True), (110, True), (111, False)])
def test_is_example_shop_range(business_id, expected):
    assert is_example_shop(business_id) is expected


def test_e10_and_e11_items_carry_is_example():
    deps.get_demo_world.cache_clear()
    snaps = InMemoryRecommendationSnapshotRepository()
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(OWNER)
    app.dependency_overrides[deps.get_demo_world] = lambda: DemoWorld()
    app.dependency_overrides[deps.get_snapshot_repository] = lambda: snaps
    try:
        client = TestClient(app, raise_server_exceptions=False)
        for call in (client.post, client.get):
            items = call(URL, headers=HDR).json()["data"]["items"]
            assert items
            assert all(i["is_example"] == is_example_shop(i["business_id"]) for i in items)
    finally:
        app.dependency_overrides.clear()
        deps.get_demo_world.cache_clear()
