import json
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from apps.core.exceptions import (
    ExternalServiceError,
    ServiceNotConfiguredError,
    UpstreamRateLimitError,
    UpstreamTimeoutError,
)
from apps.core.geo import Coordinates
from apps.routing.errors import RouteNotFoundError
from apps.routing.services.google_routes_service import (
    COMPUTE_ROUTES_URL,
    FIELD_MASK,
    GoogleRoutesService,
    parse_duration_seconds,
)
from tests.helpers import DOCUMENTED_ROUTES_EXAMPLE, route_payload

API_KEY = "ROUTES-KEY-DO-NOT-LEAK"
ORIGIN = Coordinates(41.8781, -87.6298)
DESTINATION = Coordinates(39.7684, -86.1581)


def make_service(handler) -> GoogleRoutesService:
    return GoogleRoutesService(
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


def test_parses_the_documented_example_response():
    handler, _ = respond_with(DOCUMENTED_ROUTES_EXAMPLE)

    routes = make_service(handler).compute_routes(ORIGIN, DESTINATION, None)

    assert len(routes) == 1
    assert routes[0].distance_m == 772
    assert routes[0].duration_s == 165
    assert routes[0].legs == ()
    assert len(routes[0].path) >= 2


def test_parses_labels_description_legs_and_steps():
    payload = {"routes": [route_payload(miles=100, hours=2, legs=2, steps_per_leg=3, traffic_factor=1.2)]}
    handler, _ = respond_with(payload)

    route = make_service(handler).compute_routes(ORIGIN, DESTINATION, None)[0]

    assert route.labels == ("DEFAULT_ROUTE",)
    assert route.description == "via I-99"
    assert len(route.legs) == 2
    assert all(len(leg.steps) == 3 for leg in route.legs)
    leg = route.legs[0]
    assert leg.duration_s == pytest.approx(3600)
    assert leg.static_duration_s == pytest.approx(3000)  # 3600 / 1.2
    assert all(step.static_duration_s is not None and len(step.path) == 2 for step in leg.steps)


def test_returns_every_route_the_provider_sends_default_first():
    payload = {
        "routes": [
            route_payload(miles=100, hours=2, lng=-100.0, labels=("DEFAULT_ROUTE",)),
            route_payload(miles=110, hours=2.1, lng=-100.2, labels=("DEFAULT_ROUTE_ALTERNATE",)),
        ]
    }
    handler, _ = respond_with(payload)

    routes = make_service(handler).compute_routes(ORIGIN, DESTINATION, None)

    assert [r.labels for r in routes] == [("DEFAULT_ROUTE",), ("DEFAULT_ROUTE_ALTERNATE",)]


def test_request_has_the_documented_shape_and_the_key_only_in_a_header():
    handler, captured = respond_with(DOCUMENTED_ROUTES_EXAMPLE)

    make_service(handler).compute_routes(ORIGIN, DESTINATION, None)

    request = captured[0]
    body = json.loads(request.content)
    assert request.method == "POST"
    assert str(request.url) == COMPUTE_ROUTES_URL
    assert body["origin"] == {"location": {"latLng": {"latitude": 41.8781, "longitude": -87.6298}}}
    assert body["destination"]["location"]["latLng"] == {"latitude": 39.7684, "longitude": -86.1581}
    assert body["travelMode"] == "DRIVE"
    assert body["routingPreference"] == "TRAFFIC_AWARE"
    assert body["computeAlternativeRoutes"] is True
    assert body["polylineEncoding"] == "ENCODED_POLYLINE"
    assert request.headers["X-Goog-Api-Key"] == API_KEY
    assert request.headers["X-Goog-FieldMask"] == FIELD_MASK
    assert API_KEY not in str(request.url)
    assert API_KEY not in request.content.decode()


def test_field_mask_requests_leg_and_step_detail_needed_for_eta():
    for path in (
        "routes.distanceMeters",
        "routes.duration",
        "routes.polyline.encodedPolyline",
        "routes.legs.duration",
        "routes.legs.steps.distanceMeters",
        "routes.legs.steps.staticDuration",
        "routes.legs.steps.polyline.encodedPolyline",
    ):
        assert path in FIELD_MASK.split(",")


def test_departure_time_is_sent_as_utc_rfc3339_when_given():
    handler, captured = respond_with(DOCUMENTED_ROUTES_EXAMPLE)
    departure = datetime(2026, 12, 10, 15, 30, tzinfo=timezone(timedelta(hours=-6)))  # 21:30 UTC

    make_service(handler).compute_routes(ORIGIN, DESTINATION, departure)

    assert json.loads(captured[0].content)["departureTime"] == "2026-12-10T21:30:00Z"


def test_departure_time_is_omitted_when_departing_now():
    handler, captured = respond_with(DOCUMENTED_ROUTES_EXAMPLE)

    make_service(handler).compute_routes(ORIGIN, DESTINATION, None)

    assert "departureTime" not in json.loads(captured[0].content)


@pytest.mark.parametrize("payload", [{}, {"routes": []}], ids=["absent", "empty"])
def test_no_route_found_is_a_clear_422_not_a_crash(payload):
    handler, _ = respond_with(payload)

    with pytest.raises(RouteNotFoundError) as caught:
        make_service(handler).compute_routes(ORIGIN, DESTINATION, None)

    assert caught.value.status_code == 422
    assert caught.value.code == "route_not_found"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.pop("distanceMeters"),
        lambda r: r.pop("duration"),
        lambda r: r.pop("polyline"),
        lambda r: r.update(duration="soon"),
        lambda r: r.update(distanceMeters={"a": 1}),
        lambda r: r.update(polyline={"encodedPolyline": "ab cd"}),
        lambda r: r.update(polyline={"encodedPolyline": ""}),
    ],
    ids=["no-distance", "no-duration", "no-polyline", "bad-duration", "bad-distance", "bad-polyline", "empty-polyline"],
)
def test_malformed_routes_are_rejected_rather_than_guessed(mutate):
    route = route_payload(miles=100, hours=2)
    mutate(route)
    handler, _ = respond_with({"routes": [route]})

    with pytest.raises(ExternalServiceError):
        make_service(handler).compute_routes(ORIGIN, DESTINATION, None)


def test_non_object_response_is_rejected():
    handler, _ = respond_with(["unexpected"])

    with pytest.raises(ExternalServiceError):
        make_service(handler).compute_routes(ORIGIN, DESTINATION, None)


def test_provider_errors_do_not_leak_provider_text_or_the_key(caplog):
    body = {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "Routes API has not been enabled"}}
    handler, _ = respond_with(body, status=403)

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        make_service(handler).compute_routes(ORIGIN, DESTINATION, None)

    assert "not been enabled" not in caught.value.message  # never returned to API clients
    assert "PERMISSION_DENIED" in caplog.text  # but operators can diagnose from the logs
    assert API_KEY not in caplog.text


def test_rate_limit_and_timeout_map_to_dedicated_errors():
    handler_429, _ = respond_with({}, status=429)
    with pytest.raises(UpstreamRateLimitError):
        make_service(handler_429).compute_routes(ORIGIN, DESTINATION, None)

    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(UpstreamTimeoutError):
        make_service(slow).compute_routes(ORIGIN, DESTINATION, None)


def test_missing_api_key_is_a_configuration_error():
    with pytest.raises(ServiceNotConfiguredError) as caught:
        GoogleRoutesService("", timeout_seconds=5)

    assert caught.value.status_code == 503


@pytest.mark.parametrize(
    "raw,expected",
    [("165s", 165.0), ("3.5s", 3.5), ("0s", 0.0), ("1234.000000001s", 1234.000000001), (None, None)],
)
def test_parse_duration_seconds(raw, expected):
    assert parse_duration_seconds(raw) == expected


@pytest.mark.parametrize("raw", ["165", "1h", "-5s", "s", 165, ""])
def test_parse_duration_rejects_other_formats(raw):
    with pytest.raises(ValueError):
        parse_duration_seconds(raw)

