"""Builds the weather service from Django settings."""

from django.conf import settings

from apps.weather.services.open_meteo_service import OpenMeteoService
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.services.weather_checkpoint_service import WeatherCheckpointService


def build_weather_service() -> WeatherCheckpointService:
    return WeatherCheckpointService(
        provider=OpenMeteoService(timeout_seconds=settings.UPSTREAM_TIMEOUT_SECONDS),
        cache=WeatherCacheService(ttl_seconds=settings.WEATHER_CACHE_TTL_SECONDS),
    )
