"""Thin Supabase REST (PostgREST) client. Sync, httpx only; errors become domain/app errors.

Logs method, path, status and elapsed time only: never headers or bodies.
"""

import logging
import re
import time
from typing import Any

import httpx
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.repositories import AlreadyExists, NotFoundInRepository

logger = logging.getLogger(__name__)

_CONSTRAINT = re.compile(r'constraint "([^"]+)"')


class UniqueViolation(AlreadyExists):
    """23505. `constraint` lets repositories tell which unique constraint fired (None if unparsable)."""

    def __init__(self, constraint: str | None = None):
        super().__init__(constraint)
        self.constraint = constraint


def _internal() -> AppError:
    return AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")


def translate_error(response: httpx.Response) -> Exception:
    """Map a non-2xx PostgREST response to the exception to raise. Never echoes the DB message."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return _internal()
    code = body.get("code")
    if code == "23505":
        text = f"{body.get('message') or ''} {body.get('details') or ''}"
        m = _CONSTRAINT.search(text)
        return UniqueViolation(m.group(1) if m else None)
    if code == "23503":
        return NotFoundInRepository(code)
    return _internal()  # P0001 (trigger) and everything else


class SupabaseRestClient:
    def __init__(
        self,
        base_url: str,
        service_role_key: SecretStr,
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self._key = service_role_key
        self._client = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def __repr__(self) -> str:
        return f"SupabaseRestClient(base_url={str(self._client.base_url)!r})"

    def _headers(self, prefer: bool = False) -> dict[str, str]:
        key = self._key.get_secret_value()
        h = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if key.startswith("sb_secret_"):  # new secret keys are not JWTs: apikey header only
            del h["Authorization"]
        if prefer:
            h["Prefer"] = "return=representation"
        return h

    def _request(self, method: str, table: str, *, prefer: bool = False, **kwargs: Any) -> Any:
        start = time.monotonic()
        try:
            response = self._client.request(method, f"/{table}", headers=self._headers(prefer), **kwargs)
        except (httpx.TimeoutException, httpx.TransportError):
            logger.warning("supabase %s %s failed (transport) %.0fms", method, table, _ms(start))
            raise _internal() from None
        logger.info("supabase %s %s -> %s %.0fms", method, table, response.status_code, _ms(start))
        if response.is_success:
            return response.json() if response.content else []
        raise translate_error(response)

    def select(self, table: str, params: dict[str, str] | None = None) -> list[Any]:
        return self._request("GET", table, params=params)

    def insert(self, table: str, rows: dict[str, Any] | list[dict[str, Any]]) -> list[Any]:
        return self._request("POST", table, prefer=True, json=rows)

    def update(self, table: str, params: dict[str, str], values: dict[str, Any]) -> list[Any]:
        """PATCH rows matching `params`. Zero matches -> [] (not an error): callers use it as a conditional update."""
        return self._request("PATCH", table, prefer=True, params=params, json=values)

    def rpc(self, function: str, args: dict[str, Any]) -> Any:
        """POST rpc/{function}; returns the decoded JSON, which may be a scalar."""
        return self._request("POST", f"rpc/{function}", json=args)


def _ms(start: float) -> float:
    return (time.monotonic() - start) * 1000
