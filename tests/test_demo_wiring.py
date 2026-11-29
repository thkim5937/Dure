import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.infra.memory.demo_world import DemoWorld, parse_demo_owners
from app.main import app

U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"


def test_parse_valid():
    assert parse_demo_owners(f"1:{U1}, 3:{U2}") == {1: U1, 3: U2}


@pytest.mark.parametrize("raw", [None, "", "  "])
def test_parse_empty(raw):
    assert parse_demo_owners(raw) == {}


@pytest.mark.parametrize("raw", ["1", "x:" + U1, "1:not-a-uuid", "11:" + U1, "0:" + U1])
def test_parse_malformed_has_clear_error(raw):
    with pytest.raises(ValueError, match="MEMORY_DEMO_OWNERS"):
        parse_demo_owners(raw)


def test_world_owners_and_defaults():
    w = DemoWorld({1: U1})
    assert w.ids == list(range(1, 11))
    assert w.owns(U1, 1) and not w.owns(U1, 2)
    assert all(w.get_business_access(i).verification_status == "verified" for i in w.ids)
    assert w.get_business_access(11) is None


@pytest.mark.parametrize("name,value", [("REPO_BACKEND", "supabase"), ("AI_BACKEND", "anthropic")])
def test_unimplemented_backend_fails_fast(monkeypatch, name, value):
    monkeypatch.setattr(settings, name, value)
    with pytest.raises(RuntimeError, match=f"{name}={value} is not implemented"), TestClient(app):
        pass
