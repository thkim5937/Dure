import logging
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_id import RequestIdMiddleware

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    AUTH_REQUIRED = "AUTH_REQUIRED"
    AUTH_FORBIDDEN = "AUTH_FORBIDDEN"
    BUSINESS_NOT_VERIFIED = "BUSINESS_NOT_VERIFIED"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    NOT_FOUND = "NOT_FOUND"
    REQUEST_INVALID_STATE = "REQUEST_INVALID_STATE"
    BUSINESS_NUMBER_DUPLICATE = "BUSINESS_NUMBER_DUPLICATE"
    REQUEST_VALIDATION_FAILED = "REQUEST_VALIDATION_FAILED"
    RATE_LIMITED = "RATE_LIMITED"
    AI_LIMIT_EXCEEDED = "AI_LIMIT_EXCEEDED"
    AI_TIMEOUT = "AI_TIMEOUT"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    HTTP_ERROR = "HTTP_ERROR"  # other framework HTTP errors; keeps original status


# Single source of truth for code -> HTTP status. HTTP_ERROR has no fixed status.
STATUS: dict[ErrorCode, int] = {
    ErrorCode.AUTH_REQUIRED: 401,
    ErrorCode.AUTH_FORBIDDEN: 403,
    ErrorCode.BUSINESS_NOT_VERIFIED: 403,
    ErrorCode.CONSENT_REQUIRED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.REQUEST_INVALID_STATE: 409,
    ErrorCode.BUSINESS_NUMBER_DUPLICATE: 409,
    ErrorCode.REQUEST_VALIDATION_FAILED: 422,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.AI_LIMIT_EXCEEDED: 429,
    ErrorCode.AI_TIMEOUT: 504,
    ErrorCode.AI_UNAVAILABLE: 503,
    ErrorCode.INTERNAL_ERROR: 500,
}

_FROM_STATUS = {401: ErrorCode.AUTH_REQUIRED, 403: ErrorCode.AUTH_FORBIDDEN, 404: ErrorCode.NOT_FOUND}


class AppError(Exception):
    def __init__(self, code: ErrorCode, message: str, details: list[Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or []


def _response(status: int, code: ErrorCode, message: str, details: list[Any] | None = None):
    body = {"error": {"code": code.value, "message": message, "details": details or []}}
    return JSONResponse(status_code=status, content=body)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_middleware(RequestIdMiddleware)  # handlers and X-Request-Id always come together

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return _response(STATUS[exc.code], exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        code = ErrorCode.REQUEST_VALIDATION_FAILED
        return _response(STATUS[code], code, "Request validation failed.", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = _FROM_STATUS.get(exc.status_code, ErrorCode.HTTP_ERROR)
        return _response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("Unhandled exception", exc_info=exc)
        code = ErrorCode.INTERNAL_ERROR
        res = _response(STATUS[code], code, "Internal server error.")
        # The outermost 500 handler runs outside RequestIdMiddleware's send wrapper.
        res.headers["X-Request-Id"] = getattr(request.state, "request_id", "")
        return res
