"""Structured errors (spec §20.2): every 4xx/5xx is an `ApiError` JSON body."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from navura_core.contract import ApiError

log = logging.getLogger("navura.api")

ERROR_RESPONSES = {
    400: {"model": ApiError, "description": "Bad request"},
    403: {"model": ApiError, "description": "Cross-origin write or unknown Host"},
    404: {"model": ApiError, "description": "Not found"},
    409: {"model": ApiError, "description": "Conflict with the current state"},
    422: {"model": ApiError, "description": "Invalid input"},
    500: {"model": ApiError, "description": "Server error"},
}


class ApiException(Exception):
    def __init__(self, status: int, code: str, message: str, hint: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.hint = status, code, message, hint


def error_response(status: int, code: str, message: str, hint: str | None = None) -> JSONResponse:
    return JSONResponse(ApiError(code=code, message=message, hint=hint).model_dump(), status_code=status)


_HTTP_CODES = {400: "bad_request", 401: "unauthorised", 403: "forbidden", 404: "not_found",
               405: "method_not_allowed", 409: "conflict", 413: "too_large", 415: "unsupported_type",
               422: "invalid_request", 503: "unavailable"}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiException)
    async def _api(_: Request, e: ApiException) -> JSONResponse:
        return error_response(e.status, e.code, e.message, e.hint)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException) -> JSONResponse:
        return error_response(e.status_code, _HTTP_CODES.get(e.status_code, "error"), str(e.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, e: RequestValidationError) -> JSONResponse:
        errs = e.errors()
        first = errs[0] if errs else {}
        where = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        msg = f"{where}: {first.get('msg', 'invalid')}" if where else str(first.get("msg", "invalid input"))
        return error_response(422, "invalid_request", msg, hint=f"{len(errs)} problem(s) in the request")

    @app.exception_handler(Exception)
    async def _crash(_: Request, e: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return error_response(500, "internal", f"{type(e).__name__}", hint="see data/web.log")
