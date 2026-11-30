"""Operator rehearsal of the 5-minute demo's server calls (M8-02 part 1).

Walks the demo API flow end to end (13 steps), stops at the first unexpected result and prints
one line per step plus a summary (pass/fail, elapsed, AI latencies). It is also the documented
API fallback path for demo day. Paths, params and bodies follow api/openapi.yaml.

Run: .venv/bin/python tools/rehearsal_flow.py [--api-base URL] [--sender-business-id 101]
         [--receiver-business-id 102] [--timeout 30] [--dry-run]

Env: NOOK_SENDER_TOKEN (shop 101 owner), NOOK_RECEIVER_TOKEN (shop 102 owner), NOOK_API_BASE
     (optional). Tokens are never printed or logged. --dry-run needs no tokens and no network.

Exit codes: 0 all passed, 1 unexpected API result, 2 missing token, 4 network/timeout.
"""

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

# Running a file puts tools/ (not the repo root) on sys.path; make `app` importable.
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import app  # noqa: F401  # side-effect free; fails fast if the repo root is not importable

DEFAULT_API_BASE = "https://dure.onrender.com"
SENDER_ENV, RECEIVER_ENV = "NOOK_SENDER_TOKEN", "NOOK_RECEIVER_TOKEN"
AI_STEPS = (6, 11, 13)  # latency reported in the summary
AI_TARGET_MS = 10_000

# (step, name, method, path template, actor). Placeholders: {S} sender id, {R} receiver id,
# {rid} request id, {iid} second idea id.
STEPS = [
    (1, "health", "GET", "/health", None),
    (2, "E-11 latest snapshot", "GET", "/v1/recommendations?business_id={S}", "sender"),
    (3, "E-10 new snapshot", "POST", "/v1/recommendations?business_id={S}", "sender"),
    (4, "E-11 same snapshot", "GET", "/v1/recommendations?business_id={S}", "sender"),
    (5, "E-12 match reasons", "GET", "/v1/businesses/{R}/match-reasons?business_id={S}", "sender"),
    (6, "E-18 request draft (AI)", "POST", "/v1/ai/request-message", "sender"),
    (7, "E-13 create request", "POST", "/v1/collab-requests", "sender"),
    (8, "E-13 duplicate", "POST", "/v1/collab-requests", "sender"),
    (9, "E-14 accept", "POST", "/v1/collab-requests/{rid}/accept", "receiver"),
    (10, "E-14 accept again", "POST", "/v1/collab-requests/{rid}/accept", "receiver"),
    (11, "E-19 ideas (AI)", "POST", "/v1/collab-requests/{rid}/ideas", "sender"),
    (12, "E-21 select idea 2", "POST", "/v1/collab-requests/{rid}/ideas/{iid}/select", "sender"),
    (13, "E-22 content post (AI)", "POST", "/v1/collab-requests/{rid}/contents", "sender"),
]
EXPECTED_STATUS = {7: 201, 8: 409, 10: 409, 11: 201, 13: 201}  # everything else: 200


class StepFailed(Exception):
    """Unexpected API result for the current step (exit 1)."""


def _error(response: httpx.Response) -> tuple[str | None, str]:
    try:
        err = response.json()["error"]
        return err.get("code"), f"{err.get('code')}: {err.get('message')}"
    except (ValueError, KeyError, TypeError, AttributeError):
        return None, "(no parsable error body)"


def _ai_text(label: str, text: str) -> str:
    return f"{label}_len={len(text)} {label}={text[:60]!r}"


def _check(ok: bool, what: str) -> None:
    if not ok:
        raise StepFailed(f"unexpected response: {what}")


def _check_ai_meta(data: dict[str, Any]) -> None:
    _check(data.get("ai_generated") is True and bool(data.get("disclosure")), "ai_generated/disclosure")


def _body(step: int, ctx: dict[str, Any], s_id: int, r_id: int) -> Any:
    if step == 6:
        return {"sender_business_id": s_id, "receiver_business_id": r_id, "collaboration_types": ["joint_event"]}
    if step in (7, 8):
        return {
            "sender_business_id": s_id,
            "receiver_business_id": r_id,
            "source": "ai_recommendation",
            "match_id": ctx["match_id"],
            "collaboration_types": ["joint_event"],
            "message": ctx["draft"],
        }
    if step == 13:
        return {"format": "post"}
    return None


def _handle(step: int, data: dict[str, Any], ctx: dict[str, Any], r_id: int) -> str:
    """Validate a step's data and capture ids into ctx; return the key-ids text for the line."""
    if step in (2, 3, 4):
        items = data["items"]
        order = [i["business_id"] for i in items]
        head = f"snapshot_id={data['snapshot_id']} items={len(items)}"
        if step == 2:
            return f"{head} empty_reason={data['empty_reason']}"
        if step == 3:
            entry = next((i for i in items if i["business_id"] == r_id), None)
            _check(entry is not None, f"receiver {r_id} not in recommendation list {order}")
            ctx.update(match_id=entry["match_id"], snap=(data["snapshot_id"], order))
            fields = sorted({k for i in items for k in i if "score" in k or k == "rank"})
            return f"{head} order={order} score/rank_fields={fields} match_id={entry['match_id']}"
        _check(ctx["snap"] == (data["snapshot_id"], order), f"{data['snapshot_id']} {order} differs from step 3")
        return f"{head} order={order} same_as_step_3=yes"
    if step == 5:
        _check(bool(data["reason_codes"]), "reason_codes empty")
        return f"reason_codes={data['reason_codes']}"
    if step == 6:
        _check_ai_meta(data)
        _check(bool(data["draft"]), "empty draft")
        ctx["draft"] = data["draft"]
        return _ai_text("draft", data["draft"])
    if step == 7:
        ctx["rid"] = data["request_id"]
        return f"request_id={data['request_id']} status={data['status']}"
    if step == 9:
        _check(data["project_id"] is not None, "project_id missing")
        return f"request_id={data['request_id']} project_id={data['project_id']}"
    if step == 11:
        _check(len(data["ideas"]) == 3, f"{len(data['ideas'])} ideas, expected 3")
        _check_ai_meta(data)
        ctx["iid"] = data["ideas"][1]["idea_id"]
        ids = [i["idea_id"] for i in data["ideas"]]
        return f"ideas={len(ids)} ids={ids} " + _ai_text("title", data["ideas"][0]["title"])
    if step == 12:
        _check(data["stage"] == "idea_ready" and data["is_selected"] is True, f"stage={data['stage']}")
        return f"idea_id={data['idea_id']} stage={data['stage']}"
    if step == 13:
        _check_ai_meta(data)
        return f"content_id={data['content_id']} " + _ai_text("body", data["body"])
    return ""


def run_flow(http: httpx.Client, api_base: str, tokens: dict[str, str], s_id: int, r_id: int) -> int:
    """Run the steps in order, stop at the first failure; return the exit code."""
    ctx: dict[str, Any] = {}
    outcome: dict[int, bool] = {}
    latency: dict[int, int] = {}
    t_start = time.perf_counter()

    for step, name, method, tmpl, actor in STEPS:
        path = tmpl.format(S=s_id, R=r_id, rid=ctx.get("rid"), iid=ctx.get("iid"))
        headers = {"Authorization": f"Bearer {tokens[actor]}"} if actor else {}
        t0 = time.perf_counter()
        r = http.request(method, api_base + path, headers=headers, json=_body(step, ctx, s_id, r_id))
        latency[step] = ms = int((time.perf_counter() - t0) * 1000)
        line = f"step {step:>2} {name} {method} {path} -> {r.status_code} {ms}ms X-Request-Id={r.headers.get('X-Request-Id', '-')}"
        expect = EXPECTED_STATUS.get(step, 200)
        try:
            if r.status_code != expect:
                raise StepFailed(f"expected HTTP {expect}, got {r.status_code} {_error(r)[1]}")
            if step in (8, 10):
                code, text = _error(r)
                _check(step == 10 or code == "REQUEST_INVALID_STATE", f"error {text}")
                line += f" error={code}"
            elif step != 1:
                line += " " + _handle(step, r.json()["data"], ctx, r_id)
            outcome[step] = True
            print(line)
        except (StepFailed, ValueError, KeyError, TypeError, IndexError) as exc:
            outcome[step] = False
            print(f"{line}\nFAIL: {exc}" if isinstance(exc, StepFailed) else f"{line}\nFAIL: malformed response ({exc!r})")
            break

    print("\nSummary")
    for step, name, *_ in STEPS:
        print(f"  {step:>2} {name}: {'SKIP' if step not in outcome else 'PASS' if outcome[step] else 'FAIL'}")
    print(f"total elapsed: {time.perf_counter() - t_start:.1f}s")
    for step in AI_STEPS:
        if step in latency:
            print(f"AI latency step {step}: {latency[step]}ms (target {AI_TARGET_MS}ms)")
    return 0 if len(outcome) == len(STEPS) and all(outcome.values()) else 1


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    p = argparse.ArgumentParser(description="Rehearse the demo API flow end to end.")
    p.add_argument("--api-base")
    p.add_argument("--sender-business-id", type=int, default=101)
    p.add_argument("--receiver-business-id", type=int, default=102)
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    if args.dry_run:
        for step, name, method, tmpl, actor in STEPS:
            path = tmpl.format(
                S=args.sender_business_id, R=args.receiver_business_id, rid="{request_id}", iid="{idea_id}"
            )
            print(f"step {step:>2} {name}: {method} {path} (as {actor or 'anonymous'})")
        return 0

    tokens = {"sender": os.environ.get(SENDER_ENV, "").strip(), "receiver": os.environ.get(RECEIVER_ENV, "").strip()}
    missing = [env for env, key in ((SENDER_ENV, "sender"), (RECEIVER_ENV, "receiver")) if not tokens[key]]
    if missing:
        print(f"error: environment variable(s) not set or empty: {', '.join(missing)}", file=sys.stderr)
        return 2
    api_base = (args.api_base or os.environ.get("NOOK_API_BASE") or DEFAULT_API_BASE).rstrip("/")

    try:
        with httpx.Client(timeout=args.timeout, transport=transport) as http:
            return run_flow(http, api_base, tokens, args.sender_business_id, args.receiver_business_id)
    except httpx.HTTPError as exc:
        print(f"error: network/timeout ({type(exc).__name__})", file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
