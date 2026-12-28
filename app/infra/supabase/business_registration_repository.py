"""E-03/E-04 over PostgREST rpc: rate limit (nook_consume_verification_attempt), atomic save (nook_register_business), atomic re-apply (nook_reapply_business)."""

from datetime import date

from app.core.errors import AppError, ErrorCode
from app.domain.business_registration import (
    DuplicateBusinessNumber,
    NewBusinessApplication,
    ReapplyResult,
)
from app.infra.supabase_rest import SupabaseRestClient, UniqueViolation

_REAPPLY_RESULTS = {"ok", "not_found", "forbidden", "invalid_state"}
_NUMBER_CONSTRAINTS = {"business_profiles_business_number_key", "nook_business_number_unique"}


def _internal() -> AppError:
    return AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")


class SupabaseBusinessRegistrationRepository:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def allow_attempt(self, user_id: str) -> bool:
        return self._client.rpc("nook_consume_verification_attempt", {"user_id": user_id}) is True

    def register(self, owner_id: str, application: NewBusinessApplication) -> int:
        a = application
        try:
            result = self._client.rpc(
                "nook_register_business",
                {
                    "p_owner_id": owner_id,
                    "p_business_number": a.business_number,
                    "p_representative_name": a.representative_name,
                    "p_business_name": a.business_name,
                    "p_category": a.category,
                    "p_opening_date": a.opening_date.isoformat() if a.opening_date else None,
                },
            )
        except UniqueViolation as exc:
            if exc.constraint in _NUMBER_CONSTRAINTS:
                raise DuplicateBusinessNumber from None
            raise _internal() from None
        if isinstance(result, bool) or not isinstance(result, int) or result < 1:
            raise _internal()
        return result

    def reapply(
        self,
        business_id: int,
        owner_id: str,
        business_number: str,
        representative_name: str,
        opening_date: date | None,
    ) -> ReapplyResult:
        try:
            result = self._client.rpc(
                "nook_reapply_business",
                {
                    "p_business_id": business_id,
                    "p_owner_id": owner_id,
                    "p_business_number": business_number,
                    "p_representative_name": representative_name,
                    "p_opening_date": opening_date.isoformat() if opening_date else None,
                },
            )
        except UniqueViolation as exc:
            if exc.constraint in _NUMBER_CONSTRAINTS:
                raise DuplicateBusinessNumber from None
            raise _internal() from None
        outcome = result.get("result") if isinstance(result, dict) else None
        if outcome not in _REAPPLY_RESULTS:
            raise _internal()
        return outcome
