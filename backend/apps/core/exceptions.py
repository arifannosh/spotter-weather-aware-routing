"""Application error types and the single place where errors become HTTP responses.

Services raise ``ApplicationError`` subclasses and know nothing about HTTP framing.
``api_exception_handler`` (registered in ``REST_FRAMEWORK['EXCEPTION_HANDLER']``) turns
every failure into one consistent JSON envelope::

    {"error": {"code": "...", "message": "...", "details": ...}}

``details`` is present only for validation errors.
"""

import logging
from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


class ApplicationError(Exception):
    """Base class for expected failures raised by services.

    ``status_code`` is the HTTP status the API layer should answer with. Messages are
    shown to API clients, so they must never contain secrets or internal details.
    """

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "application_error"
    default_message: str = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class ExternalServiceError(ApplicationError):
    """An upstream provider (Google, Open-Meteo) failed or returned unusable data."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "external_service_error"
    default_message = "An upstream service is currently unavailable."


class UpstreamTimeoutError(ExternalServiceError):
    """An upstream provider did not answer within the configured timeout."""

    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "upstream_timeout"
    default_message = "An upstream service took too long to respond."


class UpstreamRateLimitError(ExternalServiceError):
    """An upstream provider is throttling us (HTTP 429 or a quota status)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "upstream_rate_limited"
    default_message = "An upstream service is rate limiting requests. Please retry shortly."


class ServiceNotConfiguredError(ApplicationError):
    """A required server-side setting (such as an API key) is missing."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_not_configured"
    default_message = "This feature is not configured on the server."


class UnprocessableRequestError(ApplicationError):
    """The request is well-formed but cannot be fulfilled (e.g. no route exists)."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "unprocessable_request"
    default_message = "The request could not be processed."


def _error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"error": error}


def _view_name(context: dict[str, Any]) -> str:
    view = context.get("view")
    return type(view).__name__ if view is not None else "unknown view"


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """Convert any exception raised inside a DRF view into the standard error envelope."""
    if isinstance(exc, ApplicationError):
        if exc.status_code >= 500:
            logger.error("%s in %s: %s", exc.code, _view_name(context), exc.message, exc_info=exc)
        else:
            logger.warning("%s in %s: %s", exc.code, _view_name(context), exc.message)
        return Response(_error_body(exc.code, exc.message), status=exc.status_code)

    response = drf_exception_handler(exc, context)  # keeps DRF headers such as ``Allow`` on 405s
    if response is None:
        # Anything unexpected: log the full traceback, but tell the client nothing internal.
        logger.exception("Unhandled exception in %s", _view_name(context), exc_info=exc)
        return Response(
            _error_body("internal_error", "An unexpected error occurred."),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(exc, ValidationError):
        response.data = _error_body("validation_error", "The request data is invalid.", response.data)
    elif isinstance(exc, APIException):
        response.data = _error_body(str(exc.get_codes()), str(exc.detail))
    return response
