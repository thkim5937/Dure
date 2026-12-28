"""E-03 over PostgREST rpc: rate limit (nook_consume_verification_attempt) and atomic save (nook_register_business)."""

from app.core.errors import AppError, ErrorCode
from app.domain.business_registration import DuplicateBusinessNumber, NewBusinessApplication
from app.infra.supabase_rest import SupabaseRestClient, UniqueViolation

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
