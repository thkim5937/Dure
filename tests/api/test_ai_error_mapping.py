import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.domain_errors import register_domain_error_handlers
from app.core.errors import register_exception_handlers
from app.domain.ai import AILimitExceeded, AIOutputInvalid, AITimeout, AIUnavailable

CASES = [
    (AILimitExceeded(20), 429, "AI_LIMIT_EXCEEDED"),
    (AITimeout(), 504, "AI_TIMEOUT"),
    (AIUnavailable(), 503, "AI_UNAVAILABLE"),
    (AIOutputInvalid("generate_ideas", "ValueError"), 500, "INTERNAL_ERROR"),
]


@pytest.mark.parametrize("exc,status,code", CASES)
def test_ai_errors_render_shared_envelope(exc, status, code):
    app = FastAPI()
    register_exception_handlers(app)
    register_domain_error_handlers(app)

    @app.get("/x")
    def x():
        raise exc

    r = TestClient(app, raise_server_exceptions=False).get("/x")
    assert r.status_code == status
    body = r.json()["error"]
    assert body["code"] == code and body["details"] == [] and isinstance(body["message"], str)


def test_output_invalid_logs_only_op_and_type(caplog):
    app = FastAPI()
    register_exception_handlers(app)
    register_domain_error_handlers(app)

    @app.get("/x")
    def x():
        raise AIOutputInvalid("generate_ideas", "ValueError")

    with caplog.at_level(logging.ERROR):
        TestClient(app, raise_server_exceptions=False).get("/x")
    assert any("generate_ideas" in r.getMessage() and "ValueError" in r.getMessage() for r in caplog.records)
