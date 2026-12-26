"""Consent recording (E-23). Pure logic: no web or database imports.

Stored under app_metadata.consents.<type> as {"accepted": bool, "version": str, "recorded_at": ISO UTC}.
Accounts created before E-23 hold a bare `True` there; `consent_accepted` keeps accepting it.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol


class ConsentType(StrEnum):
    AI_EXTERNAL_TRANSFER = "ai_external_transfer"
    TERMS_OF_SERVICE = "terms_of_service"
    PRIVACY_POLICY = "privacy_policy"
    PHONE_COLLECTION = "phone_collection"


@dataclass(frozen=True)
class ConsentItem:
    type: ConsentType
    accepted: bool
    version: str


@dataclass(frozen=True)
class RecordedConsent:
    type: ConsentType
    accepted: bool
    version: str
    recorded_at: datetime


class ConsentRepository(Protocol):
    def record(self, user_id: str, items: list[ConsentItem]) -> list[RecordedConsent]:
        """Record items for the user, keeping other app_metadata fields and earlier consents.

        Same type, version and accepted as already stored keeps the original recorded_at.
        Raises AppError(INTERNAL_ERROR) when the store fails.
        """
        ...


def consent_accepted(value: Any) -> bool:
    """True for the legacy bare `True` or a recorded {"accepted": True, ...}."""
    if isinstance(value, dict):
        return value.get("accepted") is True
    return value is True


def _stamp(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _same(stored: Any, item: ConsentItem) -> datetime | None:
    """The stored recorded_at if `stored` already says exactly what `item` says."""
    if not isinstance(stored, dict):
        return None
    if stored.get("accepted") is not item.accepted or stored.get("version") != item.version:
        return None
    try:
        return datetime.fromisoformat(stored["recorded_at"])
    except (KeyError, TypeError, ValueError):
        return None


def merge_consents(
    existing: Any, items: Iterable[ConsentItem], clock: Callable[[], datetime]
) -> tuple[dict[str, Any] | None, list[RecordedConsent]]:
    """Return (new consents object or None when nothing changed, the recorded items).

    Entries of types not in `items` are copied as they are, legacy `True` values included.
    """
    consents = dict(existing) if isinstance(existing, Mapping) else {}
    stamp = _stamp(clock())
    changed = False
    recorded = []
    for item in items:
        at = _same(consents.get(item.type.value), item)
        if at is None:
            consents[item.type.value] = {
                "accepted": item.accepted,
                "version": item.version,
                "recorded_at": stamp,
            }
            at = datetime.fromisoformat(stamp)
            changed = True
        recorded.append(RecordedConsent(item.type, item.accepted, item.version, at))
    return (consents if changed else None), recorded
