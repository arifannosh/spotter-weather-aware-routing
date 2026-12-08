"""One safe way to call third-party HTTP APIs.

Every failure becomes an ``ApplicationError`` so views and the frontend see one consistent
shape. Two rules are enforced here for ALL providers:

* Logs never contain request URLs, query strings or exception text. Google's Geocoding API
  only accepts its key as a URL query parameter, so a logged URL or an ``httpx`` error message
  (which can embed the URL) would leak the key. Only the exception *type* and HTTP status
  are logged.
* Messages returned to API clients never contain upstream response bodies.
"""

import logging
from typing import Any

import httpx

from apps.core.exceptions import (
    ExternalServiceError,
    UpstreamRateLimitError,
    UpstreamTimeoutError,
)

logger = logging.getLogger(__name__)

_MAX_LOGGED_DETAIL_CHARS = 200


def error_summary(response: httpx.Response) -> str:
    """Best-effort, length-limited reason extracted from an upstream error body (for logs only).

    Understands Google's ``{"error": {"message", "status"}}`` and Open-Meteo's
    ``{"error": true, "reason"}``. Anything else yields an empty string.
    """
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    detail = ""
    error = body.get("error")
    if isinstance(error, dict):
        detail = f"{error.get('status', '')} {error.get('message', '')}".strip()
    elif isinstance(body.get("reason"), str):
        detail = body["reason"]
    return detail[:_MAX_LOGGED_DETAIL_CHARS]


class UpstreamClient:
    """Calls one provider and translates transport/HTTP failures into application errors."""

    def __init__(
        self,
        provider: str,
        *,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._provider = provider
        self._timeout_seconds = timeout_seconds
        self._client = client  # injected in tests (httpx.MockTransport); created per call otherwise

    @property
    def provider(self) -> str:
        return self._provider

    def request(
        self,
        method: str,
        url: str,
        *,
        raise_for_client_error: bool = True,
        **kwargs: Any,
    ) -> httpx.Response:
        """Send a request.

        Raises ``UpstreamTimeoutError`` on timeout, ``ExternalServiceError`` when the provider is
        unreachable or answers 5xx, and ``UpstreamRateLimitError`` on HTTP 429. Other 4xx answers
        raise ``ExternalServiceError`` unless ``raise_for_client_error`` is False, in which case
        the caller inspects the response itself (e.g. to turn a 400 into a validation message).
        """
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout_seconds)
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            logger.warning("%s request timed out (%s).", self._provider, type(exc).__name__)
            raise UpstreamTimeoutError(f"{self._provider} took too long to respond.") from None
        except httpx.HTTPError as exc:
            logger.error("%s request failed (%s).", self._provider, type(exc).__name__)
            raise ExternalServiceError(f"{self._provider} could not be reached.") from None
        finally:
            if owns_client:
                client.close()

        status_code = response.status_code
        if status_code == httpx.codes.TOO_MANY_REQUESTS:
            logger.warning("%s rate limited the request (HTTP 429).", self._provider)
            raise UpstreamRateLimitError(f"{self._provider} is rate limiting requests. Please retry shortly.")
        if status_code >= 500:
            logger.error("%s answered HTTP %s: %s", self._provider, status_code, error_summary(response))
            raise ExternalServiceError(f"{self._provider} is currently unavailable.")
        if status_code >= 400 and raise_for_client_error:
            logger.error("%s rejected the request with HTTP %s: %s", self._provider, status_code, error_summary(response))
            raise ExternalServiceError(f"{self._provider} rejected the request.")
        return response

    def parse_json(self, response: httpx.Response) -> Any:
        """Parse a response body, converting malformed JSON into an ``ExternalServiceError``."""
        try:
            return response.json()
        except ValueError:
            logger.error("%s returned a body that is not valid JSON (HTTP %s).", self._provider, response.status_code)
            raise ExternalServiceError(f"{self._provider} returned an unreadable response.") from None
