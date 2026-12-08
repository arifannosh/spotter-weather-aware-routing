"""Request validation and response shape for the weather API."""

import math
from typing import Any

from rest_framework import serializers

from apps.core.geo import Coordinates
from apps.weather.domain import CheckpointForecastRequest, CheckpointWeather

# 3 routes x a 1,000-mile trip at the finest (10 mile) interval is about 300 checkpoints.
MAX_CHECKPOINTS_PER_REQUEST = 600

# Open-Meteo's data is licensed CC BY 4.0, which requires crediting the source wherever it is shown.
WEATHER_SOURCE = {
    "name": "Open-Meteo",
    "url": "https://open-meteo.com/",
    "license": "CC BY 4.0",
}


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise serializers.ValidationError("A finite number is required.")
    return value


class CheckpointInputSerializer(serializers.Serializer):
    checkpoint_id = serializers.CharField(max_length=100)
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    # ISO 8601. Send an explicit offset; a value without one is read as UTC.
    arrival_time = serializers.DateTimeField()

    def validate_latitude(self, value: float) -> float:
        return _finite(value)

    def validate_longitude(self, value: float) -> float:
        return _finite(value)


class WeatherCheckpointsRequestSerializer(serializers.Serializer):
    checkpoints = CheckpointInputSerializer(many=True, allow_empty=False, max_length=MAX_CHECKPOINTS_PER_REQUEST)

    def validate_checkpoints(self, checkpoints: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ids = [c["checkpoint_id"] for c in checkpoints]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise serializers.ValidationError(f"checkpoint_id values must be unique; repeated: {', '.join(duplicates)}.")
        return checkpoints

    def to_requests(self) -> list[CheckpointForecastRequest]:
        return [
            CheckpointForecastRequest(
                checkpoint_id=c["checkpoint_id"],
                coordinates=Coordinates(c["latitude"], c["longitude"]),
                arrival_time=c["arrival_time"],
            )
            for c in self.validated_data["checkpoints"]
        ]


# --- Response ---------------------------------------------------------------


class WeatherValuesSerializer(serializers.Serializer):
    """The weather part of a checkpoint. Reused when weather is embedded in another response."""

    status = serializers.CharField()
    forecast_time = serializers.DateTimeField(allow_null=True)
    wind_mph = serializers.FloatField(allow_null=True)
    rain_inches_per_hour = serializers.FloatField(allow_null=True)
    snow_inches_per_hour = serializers.FloatField(allow_null=True)
    unavailable_reason = serializers.CharField(allow_null=True)


class CheckpointWeatherSerializer(WeatherValuesSerializer):
    checkpoint_id = serializers.CharField()
    arrival_time = serializers.DateTimeField()


def serialize_weather(results: list[CheckpointWeather]) -> dict[str, Any]:
    available = sum(1 for r in results if r.unavailable_reason is None)
    return {
        "source": WEATHER_SOURCE,
        "available_count": available,
        "unavailable_count": len(results) - available,
        "checkpoints": CheckpointWeatherSerializer(results, many=True).data,
    }
