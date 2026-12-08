"""Caching of hourly forecasts, so repeated or overlapping trips do not call Open-Meteo again.

Forecasts are cached per ~1 km grid cell (coordinates rounded to 2 decimals; the weather models are
far coarser than that). Each entry remembers how far into the future its window reaches, so a later
request that needs a longer window is a miss rather than a silently truncated hit.

Uses Django's cache framework (in-process memory by default; point ``CACHES`` at Redis or similar to
share it across workers). A failing cache never breaks a request: it is treated as a miss.
"""

import logging
from dataclasses import dataclass

from django.core.cache import DEFAULT_CACHE_ALIAS, caches
from django.core.cache.backends.base import BaseCache

from apps.core.geo import Coordinates
from apps.weather.domain import HourlySeries

logger = logging.getLogger(__name__)

GRID_DECIMALS = 2
_KEY_PREFIX = "weather:v1:"


@dataclass(frozen=True)
class _CacheEntry:
    window_end_epoch: int  # exclusive end of the UTC window the entry was requested for
    series: HourlySeries


class WeatherCacheService:
    def __init__(self, *, ttl_seconds: float, cache: BaseCache | None = None) -> None:
        self._ttl_seconds = ttl_seconds
        self._cache = cache

    @property
    def _backend(self) -> BaseCache:
        return self._cache or caches[DEFAULT_CACHE_ALIAS]

    @staticmethod
    def grid_point(coordinates: Coordinates) -> Coordinates:
        """Snap to the grid. ``+ 0.0`` turns a negative zero into zero so keys stay stable."""
        return Coordinates(
            round(coordinates.latitude, GRID_DECIMALS) + 0.0,
            round(coordinates.longitude, GRID_DECIMALS) + 0.0,
        )

    @staticmethod
    def _key(point: Coordinates) -> str:
        return f"{_KEY_PREFIX}{point.latitude:.{GRID_DECIMALS}f}:{point.longitude:.{GRID_DECIMALS}f}"

    def get(self, point: Coordinates, required_window_end_epoch: int) -> HourlySeries | None:
        """The cached series for ``point`` if it reaches at least ``required_window_end_epoch``."""
        try:
            entry = self._backend.get(self._key(point))
        except Exception as exc:  # noqa: BLE001 - a broken cache must not break the request
            logger.warning("Weather cache read failed (%s); treating as a miss.", type(exc).__name__)
            return None
        if isinstance(entry, _CacheEntry) and entry.window_end_epoch >= required_window_end_epoch:
            return entry.series
        return None

    def put(self, point: Coordinates, window_end_epoch: int, series: HourlySeries) -> None:
        try:
            self._backend.set(self._key(point), _CacheEntry(window_end_epoch, series), timeout=self._ttl_seconds)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Weather cache write failed (%s); continuing without caching.", type(exc).__name__)
