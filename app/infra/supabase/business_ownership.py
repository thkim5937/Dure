"""Supabase REST adapter for BusinessAccessReader (guards) and BusinessOwnership (TRD 4.4).

Reads business_profiles only. owner_id == token sub; verification is the raw verification_status.
"""

import uuid

from app.domain.repositories import BusinessAccess
from app.infra.supabase_rest import SupabaseRestClient

TABLE = "business_profiles"
COLUMNS = "id,owner_id,verification_status"


class SupabaseBusinessOwnership:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def get_business_access(self, business_id: int) -> BusinessAccess | None:
        if isinstance(business_id, bool) or not isinstance(business_id, int):
            raise TypeError("business_id must be an int")
        rows = self._client.select(TABLE, {"select": COLUMNS, "id": f"eq.{business_id}", "limit": "1"})
        if not rows:
            return None
        row = rows[0]
        return BusinessAccess(str(row["owner_id"]), row["verification_status"])

    def owns(self, owner_id: str, business_id: int) -> bool:
        try:
            sub = str(uuid.UUID(owner_id))  # never send an unvalidated string to PostgREST
        except (ValueError, AttributeError, TypeError):
            return False
        access = self.get_business_access(business_id)
        return access is not None and access.owner_id == sub
