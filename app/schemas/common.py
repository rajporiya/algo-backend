from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    details: dict[str, Any] | list[dict[str, Any]] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    message: str
    error: ErrorBody


ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "The request is invalid."},
    401: {"model": ErrorResponse, "description": "Authentication is required or invalid."},
    403: {"model": ErrorResponse, "description": "The caller is not authorized."},
    404: {"model": ErrorResponse, "description": "The requested resource was not found."},
    409: {"model": ErrorResponse, "description": "The request conflicts with existing data."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
    503: {"model": ErrorResponse, "description": "A required service is unavailable."},
}
