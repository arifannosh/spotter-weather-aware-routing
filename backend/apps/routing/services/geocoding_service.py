"""Google Geocoding API integration: free-text address -> coordinates.

Uses the Geocoding API v3 JSON endpoint, whose response format is fully documented. v3 only
accepts the API key as a URL query parameter, which is why every outbound call goes through
``UpstreamClient`` (it never logs URLs or exception text).
"""

import logging
from typing import Any

import httpx

from apps.core.exceptions import (
    ExternalServiceError,
    ServiceNotConfiguredError,
    UpstreamRateLimitError,
)
from apps.core.geo import Coordinates
from apps.core.upstream import UpstreamClient
from apps.routing.domain import GeocodedLocation
from apps.routing.errors import LocationNotFoundError

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://maps.googleapis.com/maps/api/geocode/json"
PROVIDER_NAME = "Google Geocoding"


class GoogleGeocodingService:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ServiceNotConfiguredError(
                "Google Geocoding is not configured on the server. Set GOOGLE_ROUTES_API_KEY."
            )
        self._api_key = api_key
        self._http = UpstreamClient(PROVIDER_NAME, timeout_seconds=timeout_seconds, client=client)

    def geocode(self, query: str, *, field: str = "location") -> GeocodedLocation:
        """Resolve one address. ``field`` ("origin"/"destination") only labels error messages."""
        response = self._http.request(
            "GET", GEOCODING_URL, params={"address": query, "key": self._api_key}
        )
        body = self._http.parse_json(response)
        if not isinstance(body, dict):
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable response.")

        status = body.get("status")
        if status == "OK":
            return self._parse_first_result(query, body)
        if status == "ZERO_RESULTS":
            raise LocationNotFoundError(f"No location could be found for the {field} you entered.")
        if status == "OVER_QUERY_LIMIT":
            logger.warning("%s reported OVER_QUERY_LIMIT.", PROVIDER_NAME)
            raise UpstreamRateLimitError(f"{PROVIDER_NAME} is rate limiting requests. Please retry shortly.")

        # REQUEST_DENIED, OVER_DAILY_LIMIT (invalid key / billing off / cap hit), INVALID_REQUEST,
        # UNKNOWN_ERROR or anything undocumented. The provider's message is logged (never returned).
        logger.error(
            "%s returned status %s: %s",
            PROVIDER_NAME,
            status,
            str(body.get("error_message", ""))[:200],
        )
        if status == "UNKNOWN_ERROR":
            raise ExternalServiceError(f"{PROVIDER_NAME} is temporarily unavailable. Please retry.")
        raise ExternalServiceError(f"{PROVIDER_NAME} did not accept the request.")

    @staticmethod
    def _parse_first_result(query: str, body: dict[str, Any]) -> GeocodedLocation:
        """Take the first result: the API orders results by relevance."""
        try:
            result = body["results"][0]
            location = result["geometry"]["location"]
            coordinates = Coordinates(float(location["lat"]), float(location["lng"]))
            return GeocodedLocation(
                query=query,
                formatted_address=str(result["formatted_address"]),
                coordinates=coordinates,
                partial_match=bool(result.get("partial_match", False)),
                location_type=result["geometry"].get("location_type"),
            )
        except (KeyError, IndexError, TypeError, ValueError):
            logger.error("%s returned an OK result that could not be parsed.", PROVIDER_NAME)
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable response.") from None
