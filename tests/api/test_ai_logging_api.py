"""M8-01 / BR-REQ-35: a real E-19 call logs only the six metadata keys, never prompt, output, user id or key."""
# ruff: noqa: F811 (the env fixture is reused from test_ai_ideas)

import logging
from datetime import UTC, datetime

from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.ai import IdeaDraft
from app.domain.collab_request import CollabType, NewCollabRequest, RequestSource, RequestStatus
from app.main import app
from tests.api.test_ai_ideas import ALICE, HDR, env  # noqa: F401

PROMPT, OUTPUT, KEY = "PROMPT-MARKER-QZX", "OUTPUT-MARKER-QZX", "sk-configured-KEY-QZX"
SIX = {"op_name", "input_chars", "output_chars", "latency_ms", "attempts", "outcome"}
STANDARD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class MarkerProvider:
    def generate_ideas(self, sender, receiver, collaboration_types, message, *, timeout_s=7.0):
        return [IdeaDraft(f"{OUTPUT}-{i}", OUTPUT, OUTPUT) for i in range(3)]


def test_api_call_logs_only_six_keys(env, caplog, monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr(KEY))
    requests = app.dependency_overrides[deps.get_collab_repository]()
    rid = requests.create(
        NewCollabRequest(1, 3, RequestSource.PROFILE, (CollabType.POP_UP,), message=PROMPT)
    ).id
    requests.transition(rid, RequestStatus.PENDING, RequestStatus.ACCEPTED, datetime.now(UTC))
    app.dependency_overrides[deps.get_ai_provider] = MarkerProvider

    with caplog.at_level(logging.DEBUG):
        res = env.client.post(f"/v1/collab-requests/{rid}/ideas", headers=HDR)
    assert res.status_code == 201, res.text
    assert OUTPUT in res.text  # the markers are really flowing through the call

    ai = [r for r in caplog.records if r.name == "app.ai"]
    assert len(ai) == 1
    assert set(ai[0].__dict__) - STANDARD == SIX
    for r in caplog.records:
        seen = r.getMessage() + repr(r.__dict__)
        for secret in (PROMPT, OUTPUT, ALICE, KEY):
            assert secret not in seen, (r.name, secret)
