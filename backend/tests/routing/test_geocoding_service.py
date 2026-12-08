import logging

import httpx
import pytest

from apps.core.exceptions import (
    ExternalServiceError,
    ServiceNotConfiguredError,
    UpstreamRateLimitError,
)
from apps.routing.errors import LocationNotFoundError
from apps.routing.services.geocoding_service import GEOCODING_URL, GoogleGeocodingService
from tests.helpers import geocode_payload

API_KEY = "GEOCODING-KEY-DO-NOT-LEAK"


def make_service(handler) -> GoogleGeocodingService:
    return GoogleGeocodingService(
        API_KEY,
        timeout_seconds=5,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def respond_with(payload, status=200):
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(status, json=payload)

    return handler, captured


def test_returns_coordinates_and_address_from_an_ok_response():
    handler, _ = respond_with(geocode_payload("Chicago, IL, USA", 41.8781, -87.6298))

    location = make_service(handler).geocode("chicago")

    assert location.formatted_address == "Chicago, IL, USA"
    assert (location.coordinates.latitude, location.coordinates.longitude) == (41.8781, -87.6298)
    assert location.partial_match is False
    assert location.location_type == "ROOFTOP"
    assert location.query == "chicago"


def test_request_uses_the_documented_endpoint_and_parameters():
    handler, captured = respond_with(geocode_payload("X", 1.0, 2.0))

    make_service(handler).geocode("1600 Amphitheatre Parkway")

    request = captured[0]
    assert request.method == "GET"
    assert str(request.url).startswith(GEOCODING_URL)
    assert request.url.params["address"] == "1600 Amphitheatre Parkway"
    assert request.url.params["key"] == API_KEY


def test_partial_matches_are_flagged_not_hidden():
    handler, _ = respond_with(geocode_payload("Springfield, MO, USA", 37.2, -93.3, partial=True))

    assert make_service(handler).geocode("springfeld").partial_match is True


def test_the_first_result_is_used_when_several_are_returned():
    payload = geocode_payload("First, USA", 10.0, 20.0)
    payload["results"].append(geocode_payload("Second, USA", 30.0, 40.0)["results"][0])
    handler, _ = respond_with(payload)

    assert make_service(handler).geocode("ambiguous").formatted_address == "First, USA"


def test_zero_results_is_a_422_that_names_the_field_but_not_the_input():
    handler, _ = respond_with({"status": "ZERO_RESULTS", "results": []})

    with pytest.raises(LocationNotFoundError) as caught:
        make_service(handler).geocode("zzzzqqqq nowhere", field="origin")

    assert caught.value.status_code == 422
    assert caught.value.code == "location_not_found"
    assert "origin" in caught.value.message
    assert "zzzzqqqq" not in caught.value.message


def test_over_query_limit_maps_to_the_rate_limit_error():
    handler, _ = respond_with({"status": "OVER_QUERY_LIMIT", "results": []})

    with pytest.raises(UpstreamRateLimitError):
        make_service(handler).geocode("x")


@pytest.mark.parametrize("status", ["REQUEST_DENIED", "OVER_DAILY_LIMIT", "INVALID_REQUEST", "SOMETHING_NEW"])
def test_other_failure_statuses_become_a_generic_502_and_log_the_provider_message(status, caplog):
    handler, _ = respond_with({"status": status, "error_message": "The provided API key is invalid.", "results": []})

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        make_service(handler).geocode("x")

    assert caught.value.status_code == 502
    assert "invalid" not in caught.value.message
    assert status in caplog.text
    assert API_KEY not in caplog.text


def test_unknown_error_tells_the_user_to_retry():
    handler, _ = respond_with({"status": "UNKNOWN_ERROR", "results": []})

    with pytest.raises(ExternalServiceError, match="retry"):
        make_service(handler).geocode("x")


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "OK", "results": []},
        {"status": "OK", "results": [{"formatted_address": "X"}]},
        {"status": "OK", "results": [{"formatted_address": "X", "geometry": {"location": {"lat": "north", "lng": 1}}}]},
        {"status": "OK", "results": [{"formatted_address": "X", "geometry": {"location": {"lat": 95.0, "lng": 1.0}}}]},
        ["not", "an", "object"],
    ],
    ids=["no-results", "no-geometry", "non-numeric", "out-of-range", "wrong-type"],
)
def test_unreadable_ok_responses_are_rejected(payload):
    handler, _ = respond_with(payload)

    with pytest.raises(ExternalServiceError):
        make_service(handler).geocode("x")


def test_the_key_never_appears_in_logs_when_the_network_fails(caplog):
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        make_service(handler).geocode("chicago")

    assert API_KEY not in caplog.text
    assert API_KEY not in str(caught.value)
    assert "chicago" not in caplog.text  # addresses are user data: not logged either


def test_missing_api_key_is_a_configuration_error():
    with pytest.raises(ServiceNotConfiguredError):
        GoogleGeocodingService("", timeout_seconds=5)
