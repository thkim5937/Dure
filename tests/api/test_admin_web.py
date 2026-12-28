"""/admin static page and config.json. No network; values are fictional."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

URL = "https://fictional.supabase.co"
KEY = "sb_publishable_fictional"
ROUTES = {
    "/admin": "text/html",
    "/admin/admin.js": "text/javascript",
    "/admin/admin.css": "text/css",
    "/admin/config.json": "application/json",
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SUPABASE_URL", URL)
    monkeypatch.setattr(settings, "SUPABASE_PUBLISHABLE_KEY", KEY)
    return TestClient(app)


@pytest.mark.parametrize("path,ctype", ROUTES.items())
def test_routes_content_type_and_headers(client, path, ctype):
    r = client.get(path)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(ctype)
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["x-content-type-options"] == "nosniff"
    csp = r.headers["content-security-policy"]
    for part in (
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        f"connect-src 'self' {URL}",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ):
        assert part in csp


def test_config_json_values(client):
    assert client.get("/admin/config.json").json() == {"supabase_url": URL, "publishable_key": KEY}


@pytest.mark.parametrize("key", [None, "", "sb_secret_fictional"])
def test_config_json_unavailable(client, monkeypatch, key):
    monkeypatch.setattr(settings, "SUPABASE_PUBLISHABLE_KEY", key)
    r = client.get("/admin/config.json")
    assert r.status_code == 503
    assert "sb_" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_config_json_missing_url(client, monkeypatch):
    monkeypatch.setattr(settings, "SUPABASE_URL", None)
    r = client.get("/admin/config.json")
    assert r.status_code == 503
    assert KEY not in r.text


def test_not_in_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert not [p for p in paths if p.startswith("/admin")]


def test_static_files_have_no_forbidden_apis():
    from pathlib import Path

    for f in Path("app/admin_web").iterdir():
        text = f.read_text(encoding="utf-8")
        for word in ("innerHTML", "localStorage", "sessionStorage", "console."):
            assert word not in text, (f.name, word)
