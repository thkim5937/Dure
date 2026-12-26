"""Consents in Supabase Auth app_metadata, through the Auth admin API (GET/PUT /admin/users/{id}).

GoTrue merges the PUT `app_metadata` into the stored one key by key (top level only, internal/models/user.go
UpdateAppMetaData), so we send only the `consents` key, and send it whole because nested objects are replaced.
Logs method and status only: never the path (it holds the user id), headers or bodies.
"""

import logging
import time
import uuid
from typing import Any

import httpx
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.collab_request_service import Clock, utc_now
from app.domain.consents import ConsentItem, RecordedConsent, merge_consents

logger = logging.getLogger(__name__)


class _HideUserPath(logging.Filter):
    """httpx logs every request URL at INFO; ours holds the user id, so drop those lines."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/admin/users/" not in record.getMessage()


logging.getLogger("httpx").addFilter(_HideUserPath())


def _internal() -> AppError:
    return AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")


class SupabaseConsentRepository:
    def __init__(
        self,
        base_url: str,  # <project>/auth/v1
        secret_key: SecretStr,
        clock: Clock = utc_now,
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self._key = secret_key
        self._clock = clock
        self._client = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def __repr__(self) -> str:
        return f"SupabaseConsentRepository(base_url={str(self._client.base_url)!r})"

    def _headers(self) -> dict[str, str]:
        key = self._key.get_secret_value()
        h = {"apikey": key, "Accept": "application/json", "Content-Type": "application/json"}
        if not key.startswith("sb_secret_"):  # legacy service_role JWT; sb_secret_ keys are apikey only
            h["Authorization"] = f"Bearer {key}"
        return h

    def _call(self, method: str, user_id: str, **kwargs: Any) -> dict[str, Any]:
        start = time.monotonic()
        try:
            response = self._client.request(
                method, f"/admin/users/{user_id}", headers=self._headers(), **kwargs
            )
        except httpx.HTTPError as exc:  # timeouts and transport errors; the message can hold the URL
            logger.warning("supabase auth admin %s failed (%s)", method, type(exc).__name__)
            raise _internal() from None
        logger.info(
            "supabase auth admin %s -> %s %.0fms",
            method, response.status_code, (time.monotonic() - start) * 1000,
        )  # fmt: skip
        try:
            body = response.json()
        except ValueError:
            body = None
        if not response.is_success or not isinstance(body, dict):
            raise _internal()  # never echo the upstream body
        return body

    def record(self, user_id: str, items: list[ConsentItem]) -> list[RecordedConsent]:
        try:
            user_id = str(uuid.UUID(user_id))  # keeps anything but a uuid out of the URL path
        except ValueError:
            raise _internal() from None
        meta = self._call("GET", user_id).get("app_metadata")
        existing = meta.get("consents") if isinstance(meta, dict) else None
        new, recorded = merge_consents(existing, items, self._clock)
        if new is not None:
            # ponytail: read-modify-write; two concurrent calls for one user can drop one write.
            # Fine while signup sends all consents in one request; add a retry on updated_at if not.
            self._call("PUT", user_id, json={"app_metadata": {"consents": new}})
        return recorded
