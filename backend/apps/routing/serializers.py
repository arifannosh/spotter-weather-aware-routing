"""Request validation and response shape for the routing API."""

from datetime import datetime, timedelta
from typing import Any

from django.utils import timezone
from rest_framework import serializers

from apps.core.geo import meters_to_miles
from apps.routing.domain import RouteAlternatives, RouteLeg, RoutePlan, RouteStep

CHECKPOINT_INTERVAL_CHOICES = (10, 25, 50)
DEFAULT_CHECKPOINT_INTERVAL_MILES = 25

# A departure this far in the past is tolerated (form submitted a moment after "now").
PAST_DEPARTURE_GRACE = timedelta(minutes=5)
# Matches the weather forecast horizon: later departures could not get a forecast at all.
MAX_DEPARTURE_DAYS_AHEAD = 16

_MILES_DECIMALS = 3


def _now() -> datetime:
    """Indirection so tests can pin the clock."""
    return timezone.now()


def _miles(meters: float | None) -> float | None:
    return None if meters is None else round(meters_to_miles(meters), _MILES_DECIMALS)


class RouteAlternativesRequestSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=200, trim_whitespace=True)
    destination = serializers.CharField(max_length=200, trim_whitespace=True)
    # ISO 8601. Send an explicit offset (e.g. "2026-12-08T14:30:00Z"); a value without one is read as UTC.
    departure_time = serializers.DateTimeField()
    checkpoint_interval_miles = serializers.ChoiceField(
        choices=CHECKPOINT_INTERVAL_CHOICES,
        default=DEFAULT_CHECKPOINT_INTERVAL_MILES,
    )

    def validate_departure_time(self, value: datetime) -> datetime:
        now = _now()
        if value < now - PAST_DEPARTURE_GRACE:
            raise serializers.ValidationError("Departure time cannot be in the past.")
        if value > now + timedelta(days=MAX_DEPARTURE_DAYS_AHEAD):
            raise serializers.ValidationError(
                f"Departure time must be within the next {MAX_DEPARTURE_DAYS_AHEAD} days "
                "(the range for which weather forecasts exist)."
            )
        return value


# --- Response ---------------------------------------------------------------


class GeocodedLocationSerializer(serializers.Serializer):
    query = serializers.CharField()
    formatted_address = serializers.CharField()
    latitude = serializers.FloatField(source="coordinates.latitude")
    longitude = serializers.FloatField(source="coordinates.longitude")
    partial_match = serializers.BooleanField()


class CheckpointSerializer(serializers.Serializer):
    checkpoint_id = serializers.CharField()
    route_id = serializers.CharField()
    latitude = serializers.FloatField(source="coordinates.latitude")
    longitude = serializers.FloatField(source="coordinates.longitude")
    distance_from_origin_miles = serializers.FloatField()
    distance_to_next_miles = serializers.FloatField(allow_null=True)
    arrival_time = serializers.DateTimeField()


class RouteStepSerializer(serializers.Serializer):
    distance_miles = serializers.SerializerMethodField()
    static_duration_seconds = serializers.FloatField(source="static_duration_s", allow_null=True)

    def get_distance_miles(self, step: RouteStep) -> float | None:
        return _miles(step.distance_m)


class RouteLegSerializer(serializers.Serializer):
    distance_miles = serializers.SerializerMethodField()
    duration_seconds = serializers.FloatField(source="duration_s", allow_null=True)
    static_duration_seconds = serializers.FloatField(source="static_duration_s", allow_null=True)
    steps = RouteStepSerializer(many=True)

    def get_distance_miles(self, leg: RouteLeg) -> float | None:
        return _miles(leg.distance_m)


class RoutePlanSerializer(serializers.Serializer):
    route_id = serializers.CharField()
    name = serializers.CharField()
    summary = serializers.CharField(source="route.description", allow_null=True)
    labels = serializers.ListField(child=serializers.CharField(), source="route.labels")
    distance_miles = serializers.SerializerMethodField()
    duration_seconds = serializers.FloatField(source="route.duration_s")
    arrival_time = serializers.DateTimeField()
    eta_method = serializers.CharField()
    encoded_polyline = serializers.CharField(source="route.encoded_polyline")
    legs = RouteLegSerializer(many=True, source="route.legs")
    checkpoints = CheckpointSerializer(many=True)

    def get_distance_miles(self, plan: RoutePlan) -> float:
        return round(meters_to_miles(plan.route.distance_m), _MILES_DECIMALS)


class RouteAlternativesResponseSerializer(serializers.Serializer):
    origin = GeocodedLocationSerializer()
    destination = GeocodedLocationSerializer()
    departure_time = serializers.DateTimeField()
    checkpoint_interval_miles = serializers.IntegerField()
    requested_route_count = serializers.IntegerField()
    returned_route_count = serializers.SerializerMethodField()
    notices = serializers.ListField(child=serializers.CharField())
    routes = RoutePlanSerializer(many=True, source="plans")

    def get_returned_route_count(self, result: RouteAlternatives) -> int:
        return len(result.plans)


def serialize_alternatives(result: RouteAlternatives) -> dict[str, Any]:
    return dict(RouteAlternativesResponseSerializer(result).data)
