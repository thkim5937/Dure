from typing import Any

from app.domain.collab_request_service import Clock, utc_now
from app.domain.consents import ConsentItem, RecordedConsent, merge_consents


class InMemoryConsentRepository:
    """Keeps one app_metadata dict per user id, like Supabase Auth does."""

    def __init__(self, clock: Clock = utc_now):
        self._clock = clock
        self.metadata: dict[str, dict[str, Any]] = {}

    def record(self, user_id: str, items: list[ConsentItem]) -> list[RecordedConsent]:
        meta = self.metadata.setdefault(user_id, {})
        new, recorded = merge_consents(meta.get("consents"), items, self._clock)
        if new is not None:
            meta["consents"] = new
        return recorded
