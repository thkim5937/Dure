"""The one place where domain errors become contract error codes. Messages are generic on purpose."""

import logging

from fastapi import FastAPI, Request

from app.core.errors import STATUS, ErrorCode, _response
from app.domain.ai import AILimitExceeded, AIOutputInvalid, AITimeout, AIUnavailable
from app.domain.collab_request import (
    DuplicatePendingRequest,
    Forbidden,
    InvalidRequest,
    InvalidStateTransition,
)
from app.domain.repositories import AlreadyExists, NotFoundInRepository

_MAPPING: dict[type[Exception], tuple[ErrorCode, str]] = {
    Forbidden: (ErrorCode.AUTH_FORBIDDEN, "Not allowed."),
    DuplicatePendingRequest: (
        ErrorCode.REQUEST_INVALID_STATE,
        "Request is not in a state that allows this action.",
    ),
    InvalidStateTransition: (
        ErrorCode.REQUEST_INVALID_STATE,
        "Request is not in a state that allows this action.",
    ),
    InvalidRequest: (ErrorCode.REQUEST_VALIDATION_FAILED, "Request validation failed."),
    NotFoundInRepository: (ErrorCode.NOT_FOUND, "Not found."),
    AlreadyExists: (ErrorCode.REQUEST_INVALID_STATE, "Resource already exists."),
    AILimitExceeded: (ErrorCode.AI_LIMIT_EXCEEDED, "Daily AI usage limit reached."),
    AITimeout: (ErrorCode.AI_TIMEOUT, "AI request timed out."),
    AIUnavailable: (ErrorCode.AI_UNAVAILABLE, "AI is temporarily unavailable."),
    AIOutputInvalid: (ErrorCode.INTERNAL_ERROR, "Internal server error."),
}

logger = logging.getLogger(__name__)


def register_domain_error_handlers(app: FastAPI) -> None:
    for exc_type, (code, message) in _MAPPING.items():

        async def handler(_: Request, exc: Exception, code=code, message=message):
            if isinstance(exc, AIOutputInvalid):  # op name and exception type only, never AI text
                logger.error("ai output invalid op=%s cause=%s", exc.op_name, exc.cause_type)
            return _response(STATUS[code], code, message)

        app.add_exception_handler(exc_type, handler)
