"""Plain, framework-free data types for weather. Nothing here knows about HTTP or Django."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from apps.core.geo import Coordinates


class WeatherStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class UnavailableReason(StrEnum):
    BEYOND_FORECAST_HORIZON = "beyond_forecast_horizon"  # arrival is later than the forecast reaches
    BEFORE_FORECAST_WINDOW = "before_forecast_window"  # arrival is earlier than the data returned
    MISSING_DATA = "missing_data"  # the provider has no (or invalid) value for that hour


@dataclass(frozen=True)
class CheckpointForecastRequest:
    checkpoint_id: str
    coordinates: Coordinates
    arrival_time: datetime  # timezone-aware


@dataclass(frozen=True)
class HourlySeries:
    """Hourly forecast for one location, exactly as the provider returned it (provider units).

    ``times`` are UTC epoch seconds. Precipitation-type values are totals for the hour ENDING at
    the timestamp ("sum of the preceding hour"); wind speed is the instantaneous value.
    ``None`` marks a value the provider did not supply.
    """

    times: tuple[int, ...]
    wind_kmh: tuple[float | None, ...]
    rain_mm: tuple[float | None, ...]
    showers_mm: tuple[float | None, ...]
    snowfall_cm: tuple[float | None, ...]


@dataclass(frozen=True)
class CheckpointWeather:
    checkpoint_id: str
    arrival_time: datetime
    status: WeatherStatus
    forecast_time: datetime | None = None  # the hourly timestamp that was used
    wind_mph: float | None = None
    rain_inches_per_hour: float | None = None
    snow_inches_per_hour: float | None = None
    unavailable_reason: UnavailableReason | None = None
