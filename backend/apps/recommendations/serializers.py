"""Request validation and response shape for the recommendation API."""

import math
from datetime import UTC, datetime
from typing import Any

from rest_framework import serializers

from apps.core.geo import Coordinates
from apps.recommendations.domain import Recommendation, RouteVerdict, TimelineCheckpoint, TimelineRoute
from apps.recommendations.services.forecast_timeline_service import MAX_OFFSET_HOURS, ForecastTimeline
from apps.recommendations.services.trip_analysis_service import TripAnalysis
from apps.risk.domain import CheckpointRisk, RiskLevel
from apps.risk.serializers import LoadWeightField, RiskValuesSerializer, RouteRiskSummarySerializer, serialize_risk_scales
from apps.routing.serializers import RouteAlternativesRequestSerializer, serialize_alternatives
from apps.weather.domain import CheckpointWeather
from apps.weather.serializers import WEATHER_SOURCE, CheckpointInputSerializer, WeatherValuesSerializer

# Alternatives are capped at three; a little headroom keeps the limit from being the first thing a client trips on.
MAX_TIMELINE_ROUTES = 5
# The timeline holds every checkpoint at 49 departure shifts. 300 checkpoints (three routes of 1,000 miles at the
# finest, 10 mile interval) is about 16 MB of JSON before compression; more would be too heavy for a browser to hold.
MAX_TIMELINE_CHECKPOINTS = 300


class RecommendRoutesRequestSerializer(RouteAlternativesRequestSerializer):
    """The same trip inputs as route alternatives, plus the truck's load weight (required, in pounds)."""

    load_weight_lb = LoadWeightField()


class RouteVerdictSerializer(serializers.Serializer):
    status = serializers.CharField()
    rank = serializers.IntegerField(allow_null=True)
    reason = serializers.CharField()


class RecommendationSerializer(serializers.Serializer):
    status = serializers.CharField()
    recommended_route_id = serializers.CharField(allow_null=True)
    message = serializers.CharField()
    deciding_factor = serializers.CharField(allow_null=True)
    caveats = serializers.ListField(child=serializers.CharField())


def serialize_trip_analysis(analysis: TripAnalysis) -> dict[str, Any]:
    """The routes response, with weather and risk added to every checkpoint and a verdict to every route."""
    data = serialize_alternatives(analysis.alternatives)
    recommendation: Recommendation = analysis.recommendation
    verdicts: dict[str, RouteVerdict] = {v.route_id: v for v in recommendation.verdicts}

    all_weather = [w for route in analysis.routes for w in route.weather]
    for route_data, route in zip(data["routes"], analysis.routes, strict=True):
        for checkpoint_data, weather, risk in zip(route_data["checkpoints"], route.weather, route.risk.checkpoints, strict=True):
            checkpoint_data["weather"] = WeatherValuesSerializer(weather).data
            checkpoint_data["risk"] = RiskValuesSerializer(risk).data
        route_data["risk_summary"] = RouteRiskSummarySerializer(route.risk.summary).data
        route_data["verdict"] = RouteVerdictSerializer(verdicts[route.plan.route_id]).data

    available = sum(1 for w in all_weather if w.unavailable_reason is None)
    data["load_weight_lb"] = analysis.load_weight_lb
    data["weather"] = {
        "source": WEATHER_SOURCE,
        "available_count": available,
        "unavailable_count": len(all_weather) - available,
    }
    data["recommendation"] = RecommendationSerializer(recommendation).data
    data["risk_scales"] = serialize_risk_scales()
    return data


# --- Forecast timeline -------------------------------------------------------------------------------------------------


class TimelineCheckpointSerializer(CheckpointInputSerializer):
    """A checkpoint as returned by ``/api/routes/recommend/``: id, position, distance along the route, arrival time."""

    distance_from_origin_miles = serializers.FloatField(min_value=0)

    def validate_distance_from_origin_miles(self, value: float) -> float:
        return _finite(value)


class TimelineRouteSerializer(serializers.Serializer):
    route_id = serializers.CharField(max_length=100)
    name = serializers.CharField(max_length=100)
    duration_seconds = serializers.FloatField(min_value=0)
    arrival_time = serializers.DateTimeField()
    checkpoints = TimelineCheckpointSerializer(many=True, allow_empty=False, max_length=MAX_TIMELINE_CHECKPOINTS)

    def validate_duration_seconds(self, value: float) -> float:
        return _finite(value)

    def validate_checkpoints(self, checkpoints: list[dict[str, Any]]) -> list[dict[str, Any]]:
        distances = [c["distance_from_origin_miles"] for c in checkpoints]
        if distances[0] <= 0 or any(b <= a for a, b in zip(distances, distances[1:])):
            raise serializers.ValidationError(
                "distance_from_origin_miles must be greater than 0 and strictly increasing along the route."
            )
        arrivals = [c["arrival_time"] for c in checkpoints]
        if any(b < a for a, b in zip(arrivals, arrivals[1:])):
            raise serializers.ValidationError("arrival_time must not decrease along the route.")
        return checkpoints


class ForecastTimelineRequestSerializer(serializers.Serializer):
    """The routes from a trip analysis (as that response returned them) plus the load, and how far to shift.

    The server keeps nothing between requests, so the client sends the routes back. Nothing in them is
    trusted: every number is range-checked, and weather is always fetched fresh for the coordinates given.
    """

    load_weight_lb = LoadWeightField()
    max_offset_hours = serializers.IntegerField(min_value=0, max_value=MAX_OFFSET_HOURS, default=MAX_OFFSET_HOURS)
    routes = TimelineRouteSerializer(many=True, allow_empty=False, max_length=MAX_TIMELINE_ROUTES)

    def validate_routes(self, routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        route_ids = [r["route_id"] for r in routes]
        duplicate_routes = sorted({i for i in route_ids if route_ids.count(i) > 1})
        if duplicate_routes:
            raise serializers.ValidationError(f"route_id values must be unique; repeated: {', '.join(duplicate_routes)}.")
        checkpoint_ids = [c["checkpoint_id"] for r in routes for c in r["checkpoints"]]
        if len(checkpoint_ids) > MAX_TIMELINE_CHECKPOINTS:
            raise serializers.ValidationError(
                f"At most {MAX_TIMELINE_CHECKPOINTS} checkpoints are allowed across all routes for a forecast "
                f"timeline (got {len(checkpoint_ids)}). Use a longer checkpoint interval."
            )
        duplicates = sorted({i for i in checkpoint_ids if checkpoint_ids.count(i) > 1})
        if duplicates:
            raise serializers.ValidationError(f"checkpoint_id values must be unique; repeated: {', '.join(duplicates)}.")
        return routes

    def to_routes(self) -> list[TimelineRoute]:
        return [
            TimelineRoute(
                route_id=r["route_id"],
                name=r["name"],
                duration_seconds=r["duration_seconds"],
                arrival_time=r["arrival_time"],
                checkpoints=tuple(
                    TimelineCheckpoint(
                        checkpoint_id=c["checkpoint_id"],
                        coordinates=Coordinates(c["latitude"], c["longitude"]),
                        distance_from_origin_miles=c["distance_from_origin_miles"],
                        arrival_time=c["arrival_time"],
                    )
                    for c in r["checkpoints"]
                ),
            )
            for r in self.validated_data["routes"]
        ]


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise serializers.ValidationError("A finite number is required.")
    return value


_LEVEL_JSON = {level: {"key": level.key, "label": level.label, "score": int(level)} for level in RiskLevel}


def _time_json(value: datetime | None) -> str | None:
    """The same text Django REST Framework's ``DateTimeField`` writes (UTC, ``Z`` suffix)."""
    if value is None:
        return None
    text = value.astimezone(UTC).isoformat()
    return text[:-6] + "Z" if text.endswith("+00:00") else text


def weather_json(weather: CheckpointWeather) -> dict[str, Any]:
    """Equal to ``WeatherValuesSerializer(weather).data``, built directly because it is repeated tens of thousands of times."""
    return {
        "status": str(weather.status),
        "forecast_time": _time_json(weather.forecast_time),
        "wind_mph": weather.wind_mph,
        "rain_inches_per_hour": weather.rain_inches_per_hour,
        "snow_inches_per_hour": weather.snow_inches_per_hour,
        "unavailable_reason": None if weather.unavailable_reason is None else str(weather.unavailable_reason),
    }


def risk_json(risk: CheckpointRisk) -> dict[str, Any]:
    """Equal to ``RiskValuesSerializer(risk).data``, built directly for the same reason."""
    return {
        "assessed": risk.assessed,
        "level": None if risk.level is None else _LEVEL_JSON[risk.level],
        "governing_hazards": [str(h) for h in risk.governing_hazards],
        "hazards": [
            {
                "hazard": str(h.hazard),
                "value": h.value,
                "unit": h.unit,
                "level": _LEVEL_JSON[h.level],
                "weather_level": _LEVEL_JSON[h.weather_level],
                "load_rule": None if h.load_rule is None else {"id": h.load_rule.rule_id, "description": h.load_rule.description},
            }
            for h in risk.hazards
        ],
        "explanation": risk.explanation,
        "represented_from_miles": risk.represented_from_miles,
        "represented_to_miles": risk.represented_to_miles,
    }


def serialize_forecast_timeline(timeline: ForecastTimeline) -> dict[str, Any]:
    """One entry per hour of delay. Each holds, for every route, the same ``weather`` and ``risk`` objects
    as a checkpoint in ``/api/routes/recommend/``, plus that route's summary and verdict, and one recommendation."""
    steps = []
    for step in timeline.steps:
        verdicts = {v.route_id: v for v in step.recommendation.verdicts}
        routes = []
        for shifted in step.routes:
            checkpoints = [
                {
                    "checkpoint_id": cp.checkpoint_id,
                    "arrival_time": _time_json(weather.arrival_time),
                    "weather": weather_json(weather),
                    "risk": risk_json(risk),
                }
                for cp, weather, risk in zip(shifted.route.checkpoints, shifted.weather, shifted.risk.checkpoints, strict=True)
            ]
            routes.append(
                {
                    "route_id": shifted.route.route_id,
                    "arrival_time": _time_json(shifted.arrival_time),
                    "risk_summary": RouteRiskSummarySerializer(shifted.risk.summary).data,
                    "verdict": RouteVerdictSerializer(verdicts[shifted.route.route_id]).data,
                    "checkpoints": checkpoints,
                }
            )
        steps.append(
            {
                "offset_hours": step.offset_hours,
                "routes": routes,
                "recommendation": RecommendationSerializer(step.recommendation).data,
            }
        )
    return {
        "load_weight_lb": timeline.load_weight_lb,
        "weather": {"source": WEATHER_SOURCE},
        # Said in the response so no client has to guess what a shifted departure does and does not change.
        "travel_times_note": (
            "Routes and travel times are those of the original departure; only the weather moves. Traffic at another "
            "hour could change how long each route takes, and that is not modelled."
        ),
        "steps": steps,
    }
