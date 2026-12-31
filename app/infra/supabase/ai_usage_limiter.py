"""Daily AI call limit kept in the database (nook_consume_ai_call), so it survives restarts."""

from typing import Any

from app.core.errors import AppError, ErrorCode
from app.domain.ai import AILimitExceeded
from app.domain.collab_request_service import Clock
from app.infra.supabase_rest import SupabaseRestClient


class SupabaseDailyCallLimiter:
    def __init__(self, client: SupabaseRestClient, limit: int, clock: Clock):
        self._client, self._limit, self._clock = client, limit, clock

    def check_and_count(self, user_id: Any) -> None:
        result = self._client.rpc(
            "nook_consume_ai_call",
            {
                "p_user_id": str(user_id),
                "p_usage_date": self._clock().date().isoformat(),
                "p_kind": "generation",
                "p_limit": self._limit,
            },
        )
        if result is True:
            return
        if result is False:
            raise AILimitExceeded(self._limit)
        raise AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")
