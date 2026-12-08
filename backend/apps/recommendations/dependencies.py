"""Builds the trip analysis service from the routing and weather services."""

from apps.recommendations.services.forecast_timeline_service import ForecastTimelineService
from apps.recommendations.services.trip_analysis_service import TripAnalysisService
from apps.routing.dependencies import build_route_planner
from apps.weather.dependencies import build_weather_service


def build_trip_analysis_service() -> TripAnalysisService:
    """Raises ``ServiceNotConfiguredError`` if the Google key is not set."""
    return TripAnalysisService(planner=build_route_planner(), weather=build_weather_service())


def build_forecast_timeline_service() -> ForecastTimelineService:
    """Needs only the weather service: shifting a departure calls Open-Meteo, never Google."""
    return ForecastTimelineService(weather=build_weather_service())
