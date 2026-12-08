"""The timeline builds each checkpoint's ``weather`` and ``risk`` by hand because DRF serializers took seconds
for a few thousand checkpoints. These tests pin the hand-built output to the serializers' output, so the
timeline's checkpoints always have exactly the shape ``/api/routes/recommend/`` returns."""

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from rest_framework import serializers
from rest_framework.renderers import JSONRenderer

from apps.recommendations.serializers import _time_json, risk_json, weather_json
from apps.recommendations.services.forecast_timeline_service import ForecastTimelineService
from apps.risk.serializers import RiskValuesSerializer
from apps.weather.domain import CheckpointWeather, UnavailableReason, WeatherStatus
from apps.weather.serializers import WeatherValuesSerializer
from tests.recommendations.test_forecast_timeline_service import DEPARTURE, NOW, timeline_route


def as_json(value):
    """What a client would receive: rendered by DRF's JSON renderer and parsed back."""
    return json.loads(JSONRenderer().render(value))


class VariedWeather:
    """Every kind of checkpoint weather: calm to No Travel, rain, snow, mixed hazards, and no forecast."""

    def get_weather(self, requests, now=None):
        results = []
        for i, r in enumerate(requests):
            if i % 7 == 0:
                results.append(
                    CheckpointWeather(r.checkpoint_id, r.arrival_time, WeatherStatus.UNAVAILABLE, unavailable_reason=UnavailableReason.BEYOND_FORECAST_HORIZON)
                )
            else:
                results.append(
                    CheckpointWeather(
                        r.checkpoint_id, r.arrival_time, WeatherStatus.AVAILABLE, forecast_time=r.arrival_time.replace(minute=0),
                        wind_mph=[3.2, 27.0, 38.0, 47.5, 58.0, 41.0][i % 6],
                        rain_inches_per_hour=[0.0, 0.12, 0.3, 0.6, 1.2][i % 5],
                        snow_inches_per_hour=[0.0, 0.0, 0.6, 1.5, 3.5][i % 5],
                    )
                )  # fmt: skip
        return results


@pytest.fixture(scope="module")
def timeline():
    routes = [timeline_route(1, lng=-100.0), timeline_route(2, (30.0, 60.0, 90.0), lng=-100.4)]
    return ForecastTimelineService(VariedWeather()).build(routes, 45_000.0, max_offset_hours=6, now=NOW)


def test_the_checkpoint_weather_equals_what_the_serializer_writes(timeline):
    checked = 0
    for step in timeline.steps:
        for shifted in step.routes:
            for weather in shifted.weather:
                assert weather_json(weather) == as_json(WeatherValuesSerializer(weather).data)
                checked += 1
    assert checked == 7 * 7


def test_the_checkpoint_risk_equals_what_the_serializer_writes(timeline):
    checked = 0
    for step in timeline.steps:
        for shifted in step.routes:
            for risk in shifted.risk.checkpoints:
                assert as_json(risk_json(risk)) == as_json(RiskValuesSerializer(risk).data)
                checked += 1
    assert checked == 7 * 7


def test_the_sample_covers_every_branch_the_comparison_is_meant_to_protect(timeline):
    risks = [risk for step in timeline.steps for shifted in step.routes for risk in shifted.risk.checkpoints]

    assert any(not risk.assessed for risk in risks)  # no forecast
    assert {risk.level.key for risk in risks if risk.level} == {"low", "moderate", "high", "severe", "no_travel"}
    assert any(h.load_rule is not None for risk in risks for h in risk.hazards)  # a load rule raised a level


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 12, 8, 15, 0, tzinfo=UTC),
        datetime(2026, 12, 8, 15, 0, 0, 123456, tzinfo=UTC),
        datetime(2026, 12, 8, 15, 0, tzinfo=timezone(timedelta(hours=-5))),
        datetime(2026, 12, 8, 15, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))),
        DEPARTURE,
    ],
)
def test_times_are_written_exactly_as_the_serializer_writes_them(moment):
    assert _time_json(moment) == serializers.DateTimeField().to_representation(moment)


def test_a_missing_time_is_null():
    assert _time_json(None) is None
