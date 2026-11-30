"""M7-05: operator accept script. No network: HTTP via MockTransport, REST lookup monkeypatched."""

import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from tools import accept_request as ar

TOKEN = "tok-SECRET-123"
ROW = {
    "id": 7,
    "sender_business_id": 101,
    "receiver_business_id": 102,
    "status": "pending",
    "source": "recommendation",
    "created_at": "2026-11-30T00:00:00Z",
}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("NOOK_RECEIVER_TOKEN", TOKEN)
    monkeypatch.delenv("NOOK_API_BASE", raising=False)
    calls = {"lookup": 0, "posts": []}

    def lookup(receiver_id):
        calls["lookup"] += 1
        return calls.get("row")

    monkeypatch.setattr(ar, "find_newest_pending", lookup)
    return calls


def run(capsys, args, handler=None):
    transport = httpx.MockTransport(handler or (lambda r: httpx.Response(500)))
    code = ar.main(args, transport=transport)
    out, err = capsys.readouterr()
    assert TOKEN not in out + err
    return code, out, err


def test_missing_token_exits_2(monkeypatch, capsys):
    monkeypatch.delenv("NOOK_RECEIVER_TOKEN", raising=False)
    code, _, err = run(capsys, ["--dry-run"])
    assert code == 2 and "NOOK_RECEIVER_TOKEN" in err


def test_no_pending_row_exits_3(env, capsys):
    code, out, _ = run(capsys, [])
    assert code == 3 and "no pending request" in out


def test_dry_run_prints_and_does_not_post(env, capsys):
    env["row"] = ROW
    posts = []
    code, out, _ = run(capsys, ["--dry-run"], lambda r: posts.append(r) or httpx.Response(500))
    assert code == 0 and "id=7" in out and "sender=101" in out and posts == []


def test_explicit_request_id_skips_lookup(env, capsys):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"data": {"request_id": 9, "status": "accepted", "project_id": 5}})

    code, _, _ = run(capsys, ["--request-id", "9", "--api-base", "http://x"], handler)
    assert code == 0 and env["lookup"] == 0
    assert str(seen[0].url) == "http://x/v1/collab-requests/9/accept"
    assert seen[0].headers["Authorization"] == f"Bearer {TOKEN}"


def test_200_prints_project_id(env, capsys):
    env["row"] = ROW
    h = lambda r: httpx.Response(200, json={"data": {"request_id": 7, "status": "accepted", "project_id": 42}})
    code, out, _ = run(capsys, [], h)
    assert code == 0 and "project_id=42" in out and "status=accepted" in out


def test_409_exits_1_with_error_code(env, capsys):
    env["row"] = ROW
    body = {"error": {"code": "REQUEST_INVALID_STATE", "message": "Not pending.", "details": []}}
    code, _, err = run(capsys, [], lambda r: httpx.Response(409, json=body))
    assert code == 1 and "409" in err and "REQUEST_INVALID_STATE" in err


def test_runs_as_file_from_repo_root_without_pythonpath():
    """Operator invocation: plain file run, cwd = repo root, no PYTHONPATH (pytest's sys.path must not help)."""
    root = Path(__file__).resolve().parents[2]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run(
        [sys.executable, "tools/accept_request.py", "--help"],
        cwd=root, env=env, capture_output=True, text=True, timeout=60, check=False,
    )
    assert "ModuleNotFoundError" not in proc.stderr
    assert proc.returncode == 0
    assert "usage" in proc.stdout.lower()
