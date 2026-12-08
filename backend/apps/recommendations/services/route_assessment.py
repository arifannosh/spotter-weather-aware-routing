"""Turning forecasts into risk for one route.

Shared by the trip analysis (the departure time the user chose) and the forecast timeline (the same
trip, departing later), so the two always apply identical rules.
"""

from collections.abc import Sequence

from apps.risk.domain import CheckpointRiskInput, RouteRiskAssessment, RouteRiskInput, WeatherReading
from apps.risk.services.risk_calculation_service import calculate_route_risk
from apps.weather.domain import CheckpointWeather, UnavailableReason, WeatherStatus

UNAVAILABLE_NOTES = {
    UnavailableReason.BEYOND_FORECAST_HORIZON: "its arrival time is beyond the forecast range",
    UnavailableReason.BEFORE_FORECAST_WINDOW: "its arrival time is before the forecast data starts",
    UnavailableReason.MISSING_DATA: "the forecast has missing values for that hour",
}


def weather_reading(weather: CheckpointWeather) -> WeatherReading | None:
    """The values the risk rules need, or ``None`` when the forecast is unavailable (never a guess)."""
    wind, rain, snow = weather.wind_mph, weather.rain_inches_per_hour, weather.snow_inches_per_hour
    if weather.status != WeatherStatus.AVAILABLE or wind is None or rain is None or snow is None:
        return None
    return WeatherReading(wind_mph=wind, rain_inches_per_hour=rain, snow_inches_per_hour=snow)


def assess_route(
    *,
    route_id: str,
    duration_seconds: float,
    checkpoints: Sequence[tuple[str, float]],
    weather: Sequence[CheckpointWeather],
    load_weight_lb: float,
) -> RouteRiskAssessment:
    """Risk for every checkpoint and the totals for the route.

    ``checkpoints`` holds ``(checkpoint_id, distance_from_origin_miles)`` in route order, and ``weather``
    the forecast for each of them in the same order.
    """
    risk_input = RouteRiskInput(
        route_id=route_id,
        duration_seconds=duration_seconds,
        checkpoints=tuple(
            CheckpointRiskInput(
                checkpoint_id=checkpoint_id,
                distance_from_origin_miles=distance,
                reading=weather_reading(w),
                unavailable_note=UNAVAILABLE_NOTES.get(w.unavailable_reason) if w.unavailable_reason else None,
            )
            for (checkpoint_id, distance), w in zip(checkpoints, weather, strict=True)
        ),
    )
    return calculate_route_risk(risk_input, load_weight_lb)
