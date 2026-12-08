"""Request validation and response shape for the risk API."""

import math
from typing import Any

from rest_framework import serializers

from apps.risk.domain import (
    CheckpointRiskInput,
    HazardAssessment,
    RiskLevel,
    RouteRiskAssessment,
    RouteRiskInput,
    RouteRiskSummary,
    WeatherReading,
)
from apps.risk.services.weather_risk_service import RAIN_SCALE, SNOW_SCALE, WIND_SCALE

# Above any real truck load, so a typo such as an extra zero is caught instead of silently scored.
MAX_LOAD_WEIGHT_LB = 200_000
MAX_ROUTES_PER_REQUEST = 10
MAX_CHECKPOINTS_PER_ROUTE = 600


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise serializers.ValidationError("A finite number is required.")
    return value


class LoadWeightField(serializers.FloatField):
    """Load weight in pounds. Required wherever it is used: it changes the safety rules, so it is never defaulted."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(min_value=0, max_value=MAX_LOAD_WEIGHT_LB, **kwargs)

    def to_internal_value(self, data: Any) -> float:
        return _finite(super().to_internal_value(data))


# --- Request -------------------------------------------------------------------------------------


class RiskCheckpointInputSerializer(serializers.Serializer):
    checkpoint_id = serializers.CharField(max_length=100)
    distance_from_origin_miles = serializers.FloatField(min_value=0)
    # All three weather values, or all three null when no forecast exists (as the weather endpoint returns).
    wind_mph = serializers.FloatField(min_value=0, allow_null=True)
    rain_inches_per_hour = serializers.FloatField(min_value=0, allow_null=True)
    snow_inches_per_hour = serializers.FloatField(min_value=0, allow_null=True)

    def validate_distance_from_origin_miles(self, value: float) -> float:
        return _finite(value)

    def validate_wind_mph(self, value: float | None) -> float | None:
        return value if value is None else _finite(value)

    def validate_rain_inches_per_hour(self, value: float | None) -> float | None:
        return value if value is None else _finite(value)

    def validate_snow_inches_per_hour(self, value: float | None) -> float | None:
        return value if value is None else _finite(value)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        values = [attrs["wind_mph"], attrs["rain_inches_per_hour"], attrs["snow_inches_per_hour"]]
        if any(v is None for v in values) and not all(v is None for v in values):
            raise serializers.ValidationError(
                "Provide wind_mph, rain_inches_per_hour and snow_inches_per_hour together, or set all three to null "
                "when no forecast is available."
            )
        return attrs


class RiskRouteInputSerializer(serializers.Serializer):
    route_id = serializers.CharField(max_length=100)
    duration_seconds = serializers.FloatField(min_value=0)
    checkpoints = RiskCheckpointInputSerializer(many=True, allow_empty=False, max_length=MAX_CHECKPOINTS_PER_ROUTE)

    def validate_duration_seconds(self, value: float) -> float:
        return _finite(value)

    def validate_checkpoints(self, checkpoints: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ids = [c["checkpoint_id"] for c in checkpoints]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise serializers.ValidationError(f"checkpoint_id values must be unique; repeated: {', '.join(duplicates)}.")
        distances = [c["distance_from_origin_miles"] for c in checkpoints]
        if distances[0] <= 0 or any(b <= a for a, b in zip(distances, distances[1:])):
            raise serializers.ValidationError(
                "distance_from_origin_miles must be greater than 0 and strictly increasing along the route."
            )
        return checkpoints


class RiskCalculateRequestSerializer(serializers.Serializer):
    load_weight_lb = LoadWeightField()
    routes = RiskRouteInputSerializer(many=True, allow_empty=False, max_length=MAX_ROUTES_PER_REQUEST)

    def validate_routes(self, routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ids = [r["route_id"] for r in routes]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise serializers.ValidationError(f"route_id values must be unique; repeated: {', '.join(duplicates)}.")
        return routes

    def to_route_inputs(self) -> list[RouteRiskInput]:
        def reading(c: dict[str, Any]) -> WeatherReading | None:
            if c["wind_mph"] is None:
                return None
            return WeatherReading(c["wind_mph"], c["rain_inches_per_hour"], c["snow_inches_per_hour"])

        return [
            RouteRiskInput(
                route_id=r["route_id"],
                duration_seconds=r["duration_seconds"],
                checkpoints=tuple(
                    CheckpointRiskInput(c["checkpoint_id"], c["distance_from_origin_miles"], reading(c))
                    for c in r["checkpoints"]
                ),
            )
            for r in self.validated_data["routes"]
        ]


# --- Response -------------------------------------------------------------------------------------


class RiskLevelField(serializers.Field):
    """A risk level as ``{"key": "no_travel", "label": "No Travel", "score": 5}``."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(read_only=True, **kwargs)

    def to_representation(self, value: RiskLevel) -> dict[str, Any]:
        return {"key": value.key, "label": value.label, "score": int(value)}


class LevelMilesField(serializers.Field):
    """Miles of the route at one risk level (``source="*"`` gives it the whole summary)."""

    def __init__(self, level: RiskLevel) -> None:
        super().__init__(source="*", read_only=True)
        self._level = level

    def to_representation(self, summary: RouteRiskSummary) -> float:
        return summary.miles_by_level[self._level]


class HazardAssessmentSerializer(serializers.Serializer):
    hazard = serializers.CharField()
    value = serializers.FloatField()
    unit = serializers.CharField()
    level = RiskLevelField()  # after any load rule
    weather_level = RiskLevelField()  # from the weather thresholds alone
    load_rule = serializers.SerializerMethodField()

    def get_load_rule(self, assessment: HazardAssessment) -> dict[str, str] | None:
        rule = assessment.load_rule
        return None if rule is None else {"id": rule.rule_id, "description": rule.description}


class RiskValuesSerializer(serializers.Serializer):
    """The risk part of a checkpoint. Reused when risk is embedded in another response."""

    assessed = serializers.BooleanField()
    level = RiskLevelField(allow_null=True)
    governing_hazards = serializers.ListField(child=serializers.CharField())
    hazards = HazardAssessmentSerializer(many=True)
    explanation = serializers.CharField()
    represented_from_miles = serializers.FloatField(allow_null=True)
    represented_to_miles = serializers.FloatField(allow_null=True)


class CheckpointRiskSerializer(RiskValuesSerializer):
    checkpoint_id = serializers.CharField()
    distance_from_origin_miles = serializers.FloatField()


class RouteRiskSummarySerializer(serializers.Serializer):
    route_id = serializers.CharField()
    total_distance_miles = serializers.FloatField()
    duration_seconds = serializers.FloatField()
    low_miles = LevelMilesField(RiskLevel.LOW)
    moderate_miles = LevelMilesField(RiskLevel.MODERATE)
    high_miles = LevelMilesField(RiskLevel.HIGH)
    severe_miles = LevelMilesField(RiskLevel.SEVERE)
    no_travel_miles = LevelMilesField(RiskLevel.NO_TRAVEL)
    unknown_miles = serializers.FloatField()
    assessed_miles = serializers.FloatField()
    average_risk = serializers.FloatField(allow_null=True)
    highest_level = RiskLevelField(allow_null=True)
    weather_complete = serializers.BooleanField()
    contains_no_travel = serializers.BooleanField(source="has_no_travel")


class RouteRiskSerializer(serializers.Serializer):
    route_id = serializers.CharField(source="summary.route_id")
    summary = RouteRiskSummarySerializer()
    checkpoints = CheckpointRiskSerializer(many=True)


def serialize_risk_calculation(load_weight_lb: float, assessments: list[RouteRiskAssessment]) -> dict[str, Any]:
    return {"load_weight_lb": load_weight_lb, "routes": RouteRiskSerializer(assessments, many=True).data}


def serialize_risk_scales() -> dict[str, Any]:
    """The weather bands behind every level, as plain-language ranges, read from the rules themselves so a
    legend can never disagree with them. Load rules can raise wind levels for heavy loads; these are the
    weather thresholds before that."""
    return {
        scale.hazard.value: {"unit": scale.unit, "ranges": {level.key: text for level, text in scale.ranges.items()}}
        for scale in (WIND_SCALE, RAIN_SCALE, SNOW_SCALE)
    }
