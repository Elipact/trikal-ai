"""Structured API errors: {code, message, field, request_id, retryable}."""
from __future__ import annotations


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *,
                 field: str | None = None, retryable: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field = field
        self.retryable = retryable

    def body(self, request_id: str | None) -> dict:
        return {"error": {"code": self.code, "message": self.message, "field": self.field,
                          "request_id": request_id, "retryable": self.retryable}}


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} not found")


def invalid(message: str, field: str | None = None, code: str = "invalid_input") -> ApiError:
    return ApiError(422, code, message, field=field)


def conflict(message: str, code: str = "conflict") -> ApiError:
    return ApiError(409, code, message)
