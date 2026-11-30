"""Operator acceptance of a collaboration request for the live demo (TD-02, roadmap M7-05).

The presenter sends a request as shop 101 from the app; the operator runs this on the laptop to
accept it as the receiver shop 102 through the real E-14 API (expects 200 + project_id).
Without --request-id the newest pending request for the receiver is found with one read-only
Supabase REST GET (client built like app/api/deps.py: SUPABASE_URL + /rest/v1, service role key).

Run: .venv/bin/python tools/accept_request.py [--receiver-business-id 102] [--request-id N]
                                               [--api-base URL] [--dry-run]

Env: NOOK_RECEIVER_TOKEN (required, receiver access token), NOOK_API_BASE (optional),
     SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY (from .env, lookup only).

Get the token without echoing it (mirrored screens!): request the OTP for the receiver account,
then read the code silently and export only the resulting token, e.g.
    read -rs OTP    # type the code, nothing is shown
    export NOOK_RECEIVER_TOKEN="$(...exchange OTP for access_token, as in the runbook...)"
    unset OTP
The token is never printed or logged by this script.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import httpx

# Running a file puts tools/ (not the repo root) on sys.path; make `app` importable.
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import app  # noqa: F401  # side-effect free; fails fast if the repo root is not importable

DEFAULT_API_BASE = "https://dure.onrender.com"
TOKEN_ENV = "NOOK_RECEIVER_TOKEN"
COLUMNS = "id,sender_business_id,receiver_business_id,status,source,created_at"


def find_newest_pending(receiver_business_id: int) -> dict[str, Any] | None:
    from app.api.deps import get_supabase_client  # same construction as the app; imported lazily

    rows = get_supabase_client().select(
        "collab_requests",
        {
            "select": COLUMNS,
            "receiver_business_id": f"eq.{receiver_business_id}",
            "status": "eq.pending",
            "order": "created_at.desc,id.desc",
            "limit": "1",
        },
    )
    return rows[0] if rows else None


def _error_text(response: httpx.Response) -> str:
    try:
        err = response.json()["error"]
        return f"{err.get('code')}: {err.get('message')}"
    except (ValueError, KeyError, TypeError, AttributeError):
        return "(no parsable error body)"


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    p = argparse.ArgumentParser(description="Accept a pending collab request as the receiver (demo).")
    p.add_argument("--receiver-business-id", type=int, default=102)
    p.add_argument("--request-id", type=int)
    p.add_argument("--api-base")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        print(f"error: environment variable {TOKEN_ENV} is not set or empty", file=sys.stderr)
        return 2
    api_base = (args.api_base or os.environ.get("NOOK_API_BASE") or DEFAULT_API_BASE).rstrip("/")

    if args.request_id is not None:
        request_id, row = args.request_id, {"id": args.request_id}
    else:
        row = find_newest_pending(args.receiver_business_id)
        if row is None:
            print(f"no pending request for receiver business {args.receiver_business_id}")
            return 3
        request_id = row["id"]
    print(
        f"request id={request_id} sender={row.get('sender_business_id')} "
        f"receiver={row.get('receiver_business_id', args.receiver_business_id)} "
        f"source={row.get('source')} created_at={row.get('created_at')}"
    )
    if args.dry_run:
        return 0

    try:
        with httpx.Client(timeout=30.0, transport=transport) as http:
            r = http.post(
                f"{api_base}/v1/collab-requests/{request_id}/accept",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={},
            )
    except httpx.HTTPError as exc:
        print(f"error: request failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    if r.status_code == 200:
        data = r.json()["data"]
        print(f"accepted: request_id={data['request_id']} status={data['status']} project_id={data['project_id']}")
        return 0
    print(f"error: HTTP {r.status_code} {_error_text(r)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
