"""Weather at each checkpoint's ESTIMATED ARRIVAL TIME (not at submission time).

For every checkpoint the service picks the hourly forecast closest to when the truck will be
there. Nothing is ever substituted: a checkpoint whose arrival time falls outside the forecast, or
whose forecast hour has missing values, is reported as ``unavailable`` with a reason and null values.

Time semantics
--------------
* All timestamps are UTC epoch seconds, so time zones and daylight saving cannot skew the match.
* "Closest" means the smallest absolute difference between the arrival time and the hourly
  timestamp. An exact tie (arrival at :30) goes to the LATER hour: precipitation and snowfall are
  totals for the hour *ending* at the timestamp, so the later hour is the one containing the arrival.
* A checkpoint more than 30 minutes past the last forecast hour (or before the first) has no
  closest hour and is unavailable.
"""

import logging
import math
from bisect import bisect_left
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Protocol

from django.utils import timezone

from apps.core.geo import Coordinates
from apps.weather.domain import (
    CheckpointForecastRequest,
    CheckpointWeather,
    HourlySeries,
    UnavailableReason,
    WeatherStatus,
)
from apps.weather.services.open_meteo_service import MAX_FORECAST_DAYS
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.units import cm_to_inches, kmh_to_mph, mm_to_inches

logger = logging.getLogger(__name__)

# Hourly data: the nearest hour is never more than 30 minutes from any time inside the window.
MAX_DISTANCE_TO_FORECAST_HOUR_S = 1800
_ONE_DAY = timedelta(days=1)


def select_forecast_hour(times: Sequence[int], arrival_epoch: float) -> tuple[int | None, UnavailableReason | None]:
    """Index of the hourly timestamp closest to ``arrival_epoch`` (ties go to the later hour).

    Returns ``(None, reason)`` when the arrival is outside the forecast window.
    """
    if not times:
        return None, UnavailableReason.MISSING_DATA
    position = bisect_left(times, arrival_epoch)  # first timestamp >= arrival
    candidates = [i for i in (position - 1, position) if 0 <= i < len(times)]
    # min() keeps the first minimum, so order candidates later-first to make ties favour the later hour.
    best = min(reversed(candidates), key=lambda i: abs(times[i] - arrival_epoch))
    if abs(times[best] - arrival_epoch) > MAX_DISTANCE_TO_FORECAST_HOUR_S:
        reason = UnavailableReason.BEYOND_FORECAST_HORIZON if arrival_epoch > times[-1] else UnavailableReason.BEFORE_FORECAST_WINDOW
        return None, reason
    return best, None


class ForecastProvider(Protocol):
    def fetch_hourly(self, locations: Sequence[Coordinates], forecast_days: int) -> list[HourlySeries]: ...


def _utc_midnight(moment: datetime) -> datetime:
    moment = moment.astimezone(UTC)
    return datetime(moment.year, moment.month, moment.day, tzinfo=UTC)


class WeatherCheckpointService:
    def __init__(self, provider: ForecastProvider, cache: WeatherCacheService) -> None:
        self._provider = provider
        self._cache = cache

    def get_weather(
        self,
        requests: Sequence[CheckpointForecastRequest],
        now: datetime | None = None,
    ) -> list[CheckpointWeather]:
        """Weather for every request, in the same order. Raises ``ApplicationError`` subclasses when
        the provider fails (timeout, rate limit, unreadable answer); never returns guessed values."""
        if not requests:
            return []
        now = (now or timezone.now()).astimezone(UTC)
        window_end, forecast_days = self._forecast_window(requests, now)
        window_end_epoch = int(window_end.timestamp())

        # One lookup per ~1 km grid cell, however many checkpoints share it.
        point_for = [self._cache.grid_point(r.coordinates) for r in requests]
        unique_points = list(dict.fromkeys(point_for))

        series_by_point: dict[Coordinates, HourlySeries] = {}
        to_fetch: list[Coordinates] = []
        for point in unique_points:
            cached = self._cache.get(point, window_end_epoch)
            if cached is not None:
                series_by_point[point] = cached
            else:
                to_fetch.append(point)

        if to_fetch:
            logger.info("Fetching forecasts for %d location(s); %d served from cache.", len(to_fetch), len(series_by_point))
            for point, series in zip(to_fetch, self._provider.fetch_hourly(to_fetch, forecast_days), strict=True):
                series_by_point[point] = series
                self._cache.put(point, window_end_epoch, series)

        return [self._weather_at_arrival(r, series_by_point[p]) for r, p in zip(requests, point_for)]

    @staticmethod
    def _forecast_window(requests: Sequence[CheckpointForecastRequest], now: datetime) -> tuple[datetime, int]:
        """The UTC window to request: from 00:00 today through the day of the latest arrival.

        The provider's windows are whole days starting at 00:00 UTC today. One hour of margin is
        added so an arrival late in the day still has a "closest hour" on the other side of midnight.
        """
        today = _utc_midnight(now)
        latest_arrival = max(r.arrival_time for r in requests).astimezone(UTC) + timedelta(hours=1)
        needed_end = _utc_midnight(latest_arrival) + _ONE_DAY
        window_end = min(needed_end, today + MAX_FORECAST_DAYS * _ONE_DAY)  # provider horizon
        window_end = max(window_end, today + _ONE_DAY)
        days = math.ceil((window_end - today) / _ONE_DAY)
        return window_end, days

    @staticmethod
    def _weather_at_arrival(request: CheckpointForecastRequest, series: HourlySeries) -> CheckpointWeather:
        def unavailable(reason: UnavailableReason) -> CheckpointWeather:
            return CheckpointWeather(
                checkpoint_id=request.checkpoint_id,
                arrival_time=request.arrival_time,
                status=WeatherStatus.UNAVAILABLE,
                unavailable_reason=reason,
            )

        index, reason = select_forecast_hour(series.times, request.arrival_time.timestamp())
        if index is None:
            return unavailable(reason or UnavailableReason.MISSING_DATA)

        wind = series.wind_kmh[index]
        rain = series.rain_mm[index]
        showers = series.showers_mm[index]
        snow = series.snowfall_cm[index]
        # A missing value is never treated as zero, and a neighbouring hour is never borrowed.
        if wind is None or rain is None or showers is None or snow is None or min(wind, rain, showers, snow) < 0:
            logger.warning("Forecast hour has missing or invalid values; marking checkpoint unavailable.")
            return unavailable(UnavailableReason.MISSING_DATA)

        return CheckpointWeather(
            checkpoint_id=request.checkpoint_id,
            arrival_time=request.arrival_time,
            status=WeatherStatus.AVAILABLE,
            forecast_time=datetime.fromtimestamp(series.times[index], UTC),
            wind_mph=kmh_to_mph(wind),
            # Rain = liquid precipitation (rain + showers). Open-Meteo's total `precipitation`
            # also contains snow's water equivalent, which would double count snow as rain.
            rain_inches_per_hour=mm_to_inches(rain + showers),
            snow_inches_per_hour=cm_to_inches(snow),
        )
