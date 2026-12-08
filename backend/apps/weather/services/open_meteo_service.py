"""Open-Meteo Forecast API integration (free, keyless, non-commercial tier).

Fetches hourly wind, rain, showers and snowfall for many locations, batching locations into as few
HTTP requests as possible. Units are requested explicitly AND verified in the response: if the
provider ever answers in different units, the call fails instead of converting wrongly.

Time is requested as UTC epoch seconds (``timeformat=unixtime``, ``timezone=GMT``), so no local
time zone or daylight-saving arithmetic is involved anywhere.
"""

import logging
import math
from collections.abc import Sequence
from typing import Any

import httpx

from apps.core.exceptions import ExternalServiceError, UpstreamRateLimitError
from apps.core.geo import Coordinates
from apps.core.upstream import UpstreamClient, error_summary
from apps.weather.domain import HourlySeries

logger = logging.getLogger(__name__)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
PROVIDER_NAME = "Open-Meteo"

HOURLY_VARIABLES = ("wind_speed_10m", "rain", "showers", "snowfall")
EXPECTED_UNITS = {"wind_speed_10m": "km/h", "rain": "mm", "showers": "mm", "snowfall": "cm"}

MAX_FORECAST_DAYS = 16  # documented maximum for `forecast_days`
# The documentation states no maximum number of locations per request, so stay well below any
# plausible URL-length or server limit.
MAX_LOCATIONS_PER_REQUEST = 50


class OpenMeteoService:
    def __init__(self, *, timeout_seconds: float, client: httpx.Client | None = None) -> None:
        self._http = UpstreamClient(PROVIDER_NAME, timeout_seconds=timeout_seconds, client=client)

    def fetch_hourly(self, locations: Sequence[Coordinates], forecast_days: int) -> list[HourlySeries]:
        """Hourly series for each location, in the same order. The window starts at 00:00 UTC today
        and spans ``forecast_days`` days (1 to 16)."""
        if not 1 <= forecast_days <= MAX_FORECAST_DAYS:
            raise ValueError(f"forecast_days must be between 1 and {MAX_FORECAST_DAYS}.")

        series: list[HourlySeries] = []
        for start in range(0, len(locations), MAX_LOCATIONS_PER_REQUEST):
            batch = locations[start : start + MAX_LOCATIONS_PER_REQUEST]
            series.extend(self._fetch_batch(batch, forecast_days))
        return series

    def _fetch_batch(self, batch: Sequence[Coordinates], forecast_days: int) -> list[HourlySeries]:
        response = self._http.request(
            "GET",
            FORECAST_URL,
            params={
                "latitude": ",".join(f"{c.latitude:.4f}" for c in batch),
                "longitude": ",".join(f"{c.longitude:.4f}" for c in batch),
                "hourly": ",".join(HOURLY_VARIABLES),
                "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
                "timeformat": "unixtime",
                "timezone": "GMT",
                "forecast_days": forecast_days,
            },
            raise_for_client_error=False,
        )
        if response.status_code >= 400:
            self._raise_for_client_error(response)

        body = self._http.parse_json(response)
        # One location returns an object; several return a list of objects (one per location, in order).
        items = [body] if isinstance(body, dict) else body
        if not isinstance(items, list) or len(items) != len(batch):
            returned = len(items) if isinstance(items, list) else "unreadable"
            logger.error("%s returned %s results for %s locations.", PROVIDER_NAME, returned, len(batch))
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unexpected number of results.")
        try:
            return [self._parse_location(item) for item in items]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            logger.error("%s returned a forecast that could not be parsed (%s).", PROVIDER_NAME, type(exc).__name__)
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable forecast.") from None

    @staticmethod
    def _raise_for_client_error(response: httpx.Response) -> None:
        reason = error_summary(response)
        # Open-Meteo reports an exhausted allowance as an error whose reason mentions the limit.
        if "limit" in reason.lower():
            logger.warning("%s reported a usage limit: %s", PROVIDER_NAME, reason)
            raise UpstreamRateLimitError(f"{PROVIDER_NAME} is rate limiting requests. Please retry shortly.")
        logger.error("%s rejected the request with HTTP %s: %s", PROVIDER_NAME, response.status_code, reason)
        raise ExternalServiceError(f"{PROVIDER_NAME} rejected the request.")

    @staticmethod
    def _parse_location(item: dict[str, Any]) -> HourlySeries:
        units = item["hourly_units"]
        for variable, expected in EXPECTED_UNITS.items():
            if units.get(variable) != expected:
                raise ValueError(f"Unexpected unit for {variable}.")

        hourly = item["hourly"]
        times = tuple(int(t) for t in hourly["time"])
        columns = {variable: tuple(_as_number_or_none(v) for v in hourly[variable]) for variable in HOURLY_VARIABLES}
        if any(len(column) != len(times) for column in columns.values()):
            raise ValueError("Hourly arrays differ in length.")
        return HourlySeries(
            times=times,
            wind_kmh=columns["wind_speed_10m"],
            rain_mm=columns["rain"],
            showers_mm=columns["showers"],
            snowfall_cm=columns["snowfall"],
        )


def _as_number_or_none(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("Non-numeric forecast value.")
    number = float(value)
    return number if math.isfinite(number) else None  # NaN/inf are treated as missing, never used
