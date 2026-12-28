"""Minimal admin web page. Static files only; all real work is done by /v1/admin/* with the user's token."""

from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, Response

from app.core.config import settings

router = APIRouter(include_in_schema=False)
_DIR = Path(__file__).resolve().parent.parent / "admin_web"
_KEY_PREFIX = "sb_publishable_"


def _supabase_origin() -> str:
    parts = urlsplit(settings.SUPABASE_URL or "")
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def _secure(response: Response) -> Response:
    connect = " ".join(filter(None, ["'self'", _supabase_origin()]))
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; script-src 'self'; style-src 'self'; connect-src {connect}; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    return response


def _file(name: str, media_type: str) -> Response:
    return _secure(FileResponse(_DIR / name, media_type=media_type))


@router.get("/admin")
def admin_page() -> Response:
    return _file("index.html", "text/html; charset=utf-8")


@router.get("/admin/admin.js")
def admin_js() -> Response:
    return _file("admin.js", "text/javascript; charset=utf-8")


@router.get("/admin/admin.css")
def admin_css() -> Response:
    return _file("admin.css", "text/css; charset=utf-8")


@router.get("/admin/config.json")
def admin_config() -> Response:
    url, key = settings.SUPABASE_URL, settings.SUPABASE_PUBLISHABLE_KEY
    if not url or not key or not key.startswith(_KEY_PREFIX):
        return _secure(JSONResponse({"detail": "admin page is not configured"}, status_code=503))
    return _secure(JSONResponse({"supabase_url": url, "publishable_key": key}))
