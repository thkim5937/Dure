"""E-05..E-07 over PostgREST: staff lookup, pending list (two selects), atomic decide via rpc.

Never logs business_number, representative_name or reason (the REST client logs paths only).
"""

import uuid
from datetime import datetime
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.domain.admin_verification import (
    Decision,
    DecisionInvalidState,
    DecisionNotFound,
    DecisionOk,
    DecisionResult,
    PendingVerification,
)
from app.infra.supabase_rest import SupabaseRestClient


def _internal() -> AppError:
    return AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")


def _rows(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        raise _internal()
    return value


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise _internal()
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise _internal() from None
    if parsed.tzinfo is None:
        raise _internal()
    return parsed


class SupabaseAdminVerificationRepository:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def is_staff(self, user_id: str) -> bool:
        try:
            canonical = str(uuid.UUID(user_id))  # never put an unchecked value in a filter
        except ValueError:
            return False
        rows = _rows(self._client.select("staff_accounts", {"select": "user_id", "user_id": f"eq.{canonical}"}))
        return bool(rows)

    def list_pending(self) -> list[PendingVerification]:
        profiles = _rows(
            self._client.select(
                "business_profiles",
                {
                    "select": "id,business_name,business_number,representative_name",
                    "verification_status": "eq.pending",
                },
            )
        )
        if not profiles:
            return []
        try:
            ids = [p["id"] for p in profiles]
            if not all(type(i) is int for i in ids):
                raise _internal()
            attempts = _rows(
                self._client.select(
                    "business_verifications",
                    {
                        "select": "business_id,attempt_no,applied_at,decision",
                        "business_id": "in.(" + ",".join(str(i) for i in ids) + ")",
                    },
                )
            )
            counts: dict[int, int] = {}
            open_row: dict[int, tuple[int, datetime]] = {}  # business -> (attempt_no, applied_at)
            for a in attempts:
                bid = a["business_id"]
                counts[bid] = counts.get(bid, 0) + 1
                if a["decision"] is None and (bid not in open_row or a["attempt_no"] > open_row[bid][0]):
                    open_row[bid] = (a["attempt_no"], _timestamp(a["applied_at"]))
            out = [
                PendingVerification(
                    business_id=p["id"],
                    business_name=p["business_name"],
                    business_number=_text(p["business_number"]),
                    representative_name=_text(p["representative_name"], nullable=True),
                    applied_at=open_row[p["id"]][1],
                    attempt_count=counts[p["id"]],
                )
                for p in profiles
                if p["id"] in open_row  # no open row: not reviewable, skip
            ]
        except (KeyError, TypeError):
            raise _internal() from None
        return sorted(out, key=lambda r: (r.applied_at, r.business_id))

    def decide(self, business_id: int, admin_id: str, decision: Decision, reason: str | None) -> DecisionResult:
        result = self._client.rpc(
            "nook_decide_business_verification",
            {"p_business_id": business_id, "p_admin_id": admin_id, "p_decision": decision, "p_reason": reason},
        )
        if not isinstance(result, dict):
            raise _internal()
        match result.get("result"):
            case "not_found":
                return DecisionNotFound()
            case "invalid_state":
                return DecisionInvalidState()
            case "ok":
                return DecisionOk(_timestamp(result.get("decided_at")))
        raise _internal()


def _text(value: Any, nullable: bool = False) -> str:
    if value is None and nullable:
        return ""
    if not isinstance(value, str):
        raise _internal()
    return value
