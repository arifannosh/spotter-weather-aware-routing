from datetime import UTC, datetime, timedelta

import pytest

from apps.routing import serializers
from apps.routing.serializers import RouteAlternativesRequestSerializer

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    monkeypatch.setattr(serializers, "_now", lambda: NOW)


def valid_payload(**overrides):
    payload = {
        "origin": "Chicago, IL",
        "destination": "Denver, CO",
        "departure_time": (NOW + timedelta(hours=2)).isoformat(),
        "checkpoint_interval_miles": 25,
    }
    payload.update(overrides)
    return payload


def validate(**overrides):
    serializer = RouteAlternativesRequestSerializer(data=valid_payload(**overrides))
    serializer.is_valid()
    return serializer


def test_a_valid_request_passes_and_is_normalised():
    serializer = validate(origin="  Chicago, IL  ")

    assert serializer.is_valid()
    data = serializer.validated_data
    assert data["origin"] == "Chicago, IL"
    assert data["departure_time"] == NOW + timedelta(hours=2)
    assert data["checkpoint_interval_miles"] == 25


@pytest.mark.parametrize("interval", [10, 25, 50])
def test_supported_checkpoint_intervals_are_accepted_as_integers(interval):
    serializer = validate(checkpoint_interval_miles=interval)

    assert serializer.is_valid()
    assert serializer.validated_data["checkpoint_interval_miles"] == interval
    assert isinstance(serializer.validated_data["checkpoint_interval_miles"], int)


@pytest.mark.parametrize("interval", [0, 5, 15, 100, -25, "abc"])
def test_unsupported_checkpoint_intervals_are_rejected(interval):
    assert "checkpoint_interval_miles" in validate(checkpoint_interval_miles=interval).errors


def test_the_interval_defaults_to_25_miles():
    payload = valid_payload()
    del payload["checkpoint_interval_miles"]
    serializer = RouteAlternativesRequestSerializer(data=payload)

    assert serializer.is_valid()
    assert serializer.validated_data["checkpoint_interval_miles"] == 25


@pytest.mark.parametrize("field", ["origin", "destination", "departure_time"])
def test_required_fields_are_required(field):
    payload = valid_payload()
    del payload[field]
    serializer = RouteAlternativesRequestSerializer(data=payload)

    assert not serializer.is_valid()
    assert field in serializer.errors


@pytest.mark.parametrize("field", ["origin", "destination"])
@pytest.mark.parametrize("value", ["", "   ", "x" * 201])
def test_blank_or_overlong_addresses_are_rejected(field, value):
    assert field in validate(**{field: value}).errors


def test_a_departure_in_the_past_is_rejected():
    errors = validate(departure_time=(NOW - timedelta(hours=1)).isoformat()).errors

    assert "past" in str(errors["departure_time"])


def test_a_departure_within_the_grace_period_is_accepted():
    assert validate(departure_time=(NOW - timedelta(minutes=4)).isoformat()).is_valid()


def test_a_departure_beyond_the_forecast_horizon_is_rejected():
    errors = validate(departure_time=(NOW + timedelta(days=17)).isoformat()).errors

    assert "16 days" in str(errors["departure_time"])


def test_the_last_allowed_departure_is_accepted():
    assert validate(departure_time=(NOW + timedelta(days=16)).isoformat()).is_valid()


def test_an_offset_departure_is_converted_to_the_same_instant():
    serializer = validate(departure_time="2026-12-08T09:00:00-06:00")  # 15:00 UTC

    assert serializer.is_valid()
    assert serializer.validated_data["departure_time"] == datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def test_a_naive_departure_is_read_as_utc():
    serializer = validate(departure_time="2026-12-08T15:00:00")

    assert serializer.is_valid()
    assert serializer.validated_data["departure_time"] == datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def test_a_non_date_departure_is_rejected():
    assert "departure_time" in validate(departure_time="next tuesday").errors
