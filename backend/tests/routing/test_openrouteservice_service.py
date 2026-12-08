"""OpenRouteService geocoding and routing, against ORS's documented formats.

Only the two error bodies in ``tests.helpers`` are real captures; every other payload is synthetic
(see the note there). These tests prove the parsing and error handling follow the documentation, not
that live ORS answers look exactly like it. ``check_openrouteservice_integration`` does that.
"""

import json
import logging

import httpx
import pytest

from apps.core.exceptions import (
    ExternalServiceError,
    ServiceNotConfiguredError,
    UpstreamRateLimitError,
    UpstreamTimeoutError,
)
from apps.core.geo import Coordinates
from apps.routing.domain import EtaMethod
from apps.routing.errors import LocationNotFoundError, RouteNotFoundError
from apps.routing.geometry import path_length_m
from apps.routing.services.checkpoint_service import build_segments
from apps.routing.services.openrouteservice_service import (
    DIRECTIONS_URL,
    GEOCODING_URL,
    OpenRouteServiceGeocodingService,
    OpenRouteServiceRoutesService,
)
from tests.helpers import (
    ORS_REAL_401_BODY,
    ORS_REAL_403_BODY,
    encode_polyline,
    ors_route_payload,
    pelias_payload,
)

API_KEY = "ORS-KEY-DO-NOT-LEAK"
CHICAGO = Coordinates(41.8781, -87.6298)
INDIANAPOLIS = Coordinates(39.7684, -86.1581)  # about 265 km away: too far for alternatives
JOLIET = Coordinates(41.5250, -88.0817)  # about 55 km away: close enough to ask for alternatives


def client_for(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def respond_with(payload, status=200):
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(status, json=payload)

    return handler, captured


def routes_service(handler) -> OpenRouteServiceRoutesService:
    return OpenRouteServiceRoutesService(API_KEY, timeout_seconds=5, client=client_for(handler))


def geocoder(handler) -> OpenRouteServiceGeocodingService:
    return OpenRouteServiceGeocodingService(API_KEY, timeout_seconds=5, client=client_for(handler))


def one_route(**overrides):
    return {"routes": [ors_route_payload(**{"miles": 100.0, "hours": 2.0, **overrides})]}


def limit_error(code=2004):
    return {"error": {"code": code, "message": "Request parameters exceed the server configuration limits."}}


# --- Not configured -------------------------------------------------------------------------------


@pytest.mark.parametrize("service_class", [OpenRouteServiceGeocodingService, OpenRouteServiceRoutesService])
def test_an_empty_key_means_not_configured(service_class):
    with pytest.raises(ServiceNotConfiguredError, match="OPENROUTESERVICE_API_KEY"):
        service_class("", timeout_seconds=5)


# --- Geocoding ------------------------------------------------------------------------------------


def test_geocode_reads_a_pelias_result_and_swaps_lon_lat():
    handler, _ = respond_with(pelias_payload("Chicago, IL, USA", 41.8781, -87.6298))

    place = geocoder(handler).geocode("Chicago, IL", field="origin")

    assert place.query == "Chicago, IL"
    assert place.formatted_address == "Chicago, IL, USA"
    assert place.coordinates == Coordinates(41.8781, -87.6298)
    assert place.partial_match is False
    assert place.location_type is None


def test_geocode_asks_for_one_result_and_sends_the_key_only_in_a_header():
    handler, captured = respond_with(pelias_payload("Chicago, IL, USA", 41.8781, -87.6298))

    geocoder(handler).geocode("Chicago, IL")

    request = captured[0]
    assert request.method == "GET"
    assert str(request.url).startswith(GEOCODING_URL)
    assert request.url.host == "api.heigit.org"
    assert request.url.params["text"] == "Chicago, IL"
    assert request.url.params["size"] == "1"
    assert request.headers["Authorization"] == API_KEY  # the raw key: ORS does not use "Bearer"
    assert API_KEY not in str(request.url)


def test_a_fallback_match_is_reported_as_partial():
    handler, _ = respond_with(pelias_payload("Springfield, USA", 39.8, -89.6, match_type="fallback"))

    assert geocoder(handler).geocode("12 Nowhere Rd, Springfield").partial_match is True


def test_interpolated_matches_are_not_partial():
    handler, _ = respond_with(pelias_payload("12 Main St, USA", 39.8, -89.6, match_type="interpolated"))

    assert geocoder(handler).geocode("12 Main St").partial_match is False


def test_no_features_is_location_not_found_naming_the_field():
    handler, _ = respond_with({"type": "FeatureCollection", "features": []})

    with pytest.raises(LocationNotFoundError, match="destination"):
        geocoder(handler).geocode("zzzz", field="destination")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"features": None},
        {"features": "none"},
        [],
        {"features": [{"geometry": {"coordinates": [1]}, "properties": {"label": "x"}}]},
        {"features": [{"geometry": {"coordinates": [-87.6, 41.8]}, "properties": {}}]},
        {"features": [{"geometry": {"coordinates": [-87.6, 123.0]}, "properties": {"label": "x"}}]},
        {"features": [{"properties": {"label": "x"}}]},
    ],
)
def test_an_unreadable_geocode_answer_is_an_external_error(payload):
    handler, _ = respond_with(payload)

    with pytest.raises(ExternalServiceError, match="unreadable"):
        geocoder(handler).geocode("Chicago, IL")


def test_geocode_with_a_body_that_is_not_json_is_an_external_error():
    with pytest.raises(ExternalServiceError, match="unreadable"):
        geocoder(lambda request: httpx.Response(200, text="<html>oops</html>")).geocode("Chicago, IL")


@pytest.mark.parametrize(("status", "body"), [(401, ORS_REAL_401_BODY), (403, ORS_REAL_403_BODY)])
def test_geocode_key_problems_are_reported_without_the_upstream_text(status, body, caplog):
    handler, _ = respond_with(body, status=status)

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        geocoder(handler).geocode("1600 Private Address St")

    assert "key or quota" in caught.value.message
    assert "disallowed" not in caught.value.message and "missing" not in caught.value.message
    assert API_KEY not in caplog.text
    assert "Private Address" not in caplog.text


def test_geocode_other_client_errors_are_a_generic_external_error():
    handler, _ = respond_with({"error": "bad request"}, status=400)

    with pytest.raises(ExternalServiceError, match="rejected the request"):
        geocoder(handler).geocode("Chicago, IL")


def test_geocode_maps_rate_limit_server_error_and_timeout():
    with pytest.raises(UpstreamRateLimitError):
        geocoder(lambda request: httpx.Response(429, json={})).geocode("Chicago, IL")
    with pytest.raises(ExternalServiceError, match="unavailable"):
        geocoder(lambda request: httpx.Response(503, json={})).geocode("Chicago, IL")

    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(UpstreamTimeoutError):
        geocoder(slow).geocode("Chicago, IL")


# --- Directions: the request ----------------------------------------------------------------------


def test_the_request_goes_to_the_current_host_with_lon_lat_order_and_a_header_key():
    handler, captured = respond_with(one_route())

    routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == DIRECTIONS_URL
    assert request.url.host == "api.heigit.org"  # the old api.openrouteservice.org host answers 410
    assert request.url.path.endswith("/driving-hgv/json")
    assert request.url.query == b""
    assert request.headers["Authorization"] == API_KEY
    sent = json.loads(request.content)
    assert sent["coordinates"] == [[-87.6298, 41.8781], [-86.1581, 39.7684]]  # [longitude, latitude]
    assert sent["elevation"] is False  # a 3D polyline would decode to garbage
    assert sent["instructions"] is True
    assert API_KEY not in request.content.decode()


def test_departure_time_is_accepted_but_changes_nothing():
    from datetime import UTC, datetime

    handler, captured = respond_with(one_route())
    service = routes_service(handler)

    service.compute_routes(CHICAGO, INDIANAPOLIS, None)
    service.compute_routes(CHICAGO, INDIANAPOLIS, datetime(2030, 1, 1, tzinfo=UTC))

    assert captured[0].content == captured[1].content
    assert b"departure" not in captured[1].content.lower()


def test_a_short_trip_asks_for_three_routes():
    handler, captured = respond_with(one_route())

    routes_service(handler).compute_routes(CHICAGO, JOLIET, None)

    assert json.loads(captured[0].content)["alternative_routes"] == {"target_count": 3}


def read_timeout(request: httpx.Request) -> float:
    return request.extensions["timeout"]["read"]


def test_the_alternatives_request_gets_a_longer_timeout_because_it_takes_about_ten_seconds():
    handler, captured = respond_with(one_route())

    routes_service(handler).compute_routes(CHICAGO, JOLIET, None)

    assert read_timeout(captured[0]) == 30.0  # the test service is configured with 5 seconds


def test_a_larger_configured_timeout_is_not_shortened_for_alternatives():
    handler, captured = respond_with(one_route())
    service = OpenRouteServiceRoutesService(API_KEY, timeout_seconds=60, client=client_for(handler))

    service.compute_routes(CHICAGO, JOLIET, None)

    assert read_timeout(captured[0]) == 60.0


def test_requests_for_one_route_and_the_retry_keep_the_normal_timeout():
    seen: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(read_timeout(request))
        if "alternative_routes" in json.loads(request.content):
            return httpx.Response(400, json=limit_error())
        return httpx.Response(200, json=one_route())

    service = OpenRouteServiceRoutesService(
        API_KEY, timeout_seconds=5, client=httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)
    )

    service.compute_routes(CHICAGO, JOLIET, None)  # asks for alternatives, is refused, retries for one route
    service.compute_routes(CHICAGO, INDIANAPOLIS, None)  # never asks for alternatives

    assert seen == [30.0, 5.0, 5.0]


def test_a_long_trip_does_not_ask_for_alternatives():
    handler, captured = respond_with(one_route())

    routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert "alternative_routes" not in json.loads(captured[0].content)


def test_a_refused_alternatives_request_is_retried_once_without_alternatives():
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        calls.append(sent)
        if "alternative_routes" in sent:
            return httpx.Response(400, json=limit_error())
        return httpx.Response(200, json=one_route())

    routes = routes_service(handler).compute_routes(CHICAGO, JOLIET, None)

    assert len(routes) == 1
    assert len(calls) == 2
    assert "alternative_routes" in calls[0]
    assert "alternative_routes" not in calls[1]


def test_only_the_limit_error_triggers_the_retry():
    handler, captured = respond_with({"error": {"code": 2003, "message": "bad parameter"}}, status=400)

    with pytest.raises(ExternalServiceError):
        routes_service(handler).compute_routes(CHICAGO, JOLIET, None)

    assert len(captured) == 1


def test_a_limit_error_without_alternatives_is_a_clear_unroutable_trip():
    handler, captured = respond_with(limit_error(), status=400)

    with pytest.raises(RouteNotFoundError, match="too far apart|this far apart"):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert len(captured) == 1  # nothing to retry: alternatives were never requested


def test_a_limit_error_that_persists_after_the_retry_is_reported_once():
    handler, captured = respond_with(limit_error(), status=400)

    with pytest.raises(RouteNotFoundError):
        routes_service(handler).compute_routes(CHICAGO, JOLIET, None)

    assert len(captured) == 2  # one retry, never a loop


# --- Directions: errors ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", [2009, 2010])
def test_route_not_found_and_point_not_found_are_route_not_found(code, caplog):
    message = "Could not find routable point within a radius of 350.0 meters of specified coordinate 0: -87.6 41.8."
    handler, _ = respond_with({"error": {"code": code, "message": message}}, status=404)

    with caplog.at_level(logging.DEBUG), pytest.raises(RouteNotFoundError):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert "-87.6" not in caplog.text  # the upstream text carries the user's coordinates


def test_a_404_without_a_known_error_code_is_not_reported_as_no_route():
    handler, _ = respond_with({"error": "Not Found"}, status=404)

    with pytest.raises(ExternalServiceError) as caught:
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert not isinstance(caught.value, RouteNotFoundError)


@pytest.mark.parametrize(("status", "body"), [(401, ORS_REAL_401_BODY), (403, ORS_REAL_403_BODY)])
def test_key_problems_name_the_key_or_quota_without_leaking_anything(status, body, caplog):
    handler, _ = respond_with(body, status=status)

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert "key or quota" in caught.value.message
    assert API_KEY not in caplog.text
    assert API_KEY not in caught.value.message


def test_other_client_errors_are_a_generic_external_error():
    handler, _ = respond_with({"error": {"code": 2003, "message": "x"}}, status=400)

    with pytest.raises(ExternalServiceError, match="rejected the request"):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)


def test_a_rejection_logs_the_status_and_code_but_not_the_upstream_text(caplog):
    message = "Parameter 'coordinates' is invalid near -87.6298 41.8781"
    handler, _ = respond_with({"error": {"code": 2003, "message": message}}, status=400)

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert "HTTP 400" in caplog.text and "2003" in caplog.text
    assert "-87.6298" not in caplog.text and "invalid" not in caplog.text


def test_rate_limit_server_error_and_timeout_use_the_shared_mapping():
    with pytest.raises(UpstreamRateLimitError):
        routes_service(lambda request: httpx.Response(429, json={})).compute_routes(CHICAGO, INDIANAPOLIS, None)
    with pytest.raises(ExternalServiceError, match="unavailable"):
        routes_service(lambda request: httpx.Response(500, json={})).compute_routes(CHICAGO, INDIANAPOLIS, None)

    def slow(request):
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(UpstreamTimeoutError):
        routes_service(slow).compute_routes(CHICAGO, INDIANAPOLIS, None)


@pytest.mark.parametrize("payload", [{}, {"routes": []}, {"routes": None}])
def test_no_routes_is_route_not_found(payload):
    handler, _ = respond_with(payload)

    with pytest.raises(RouteNotFoundError):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)


def test_a_body_that_is_not_json_or_not_an_object_is_an_external_error():
    with pytest.raises(ExternalServiceError, match="unreadable"):
        routes_service(lambda request: httpx.Response(200, text="nope")).compute_routes(CHICAGO, INDIANAPOLIS, None)
    handler, _ = respond_with([1, 2, 3])
    with pytest.raises(ExternalServiceError, match="unreadable"):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)


def _without(key, route):
    return {k: v for k, v in route.items() if k != key}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: _without("geometry", r),
        lambda r: {**r, "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}},  # GeoJSON, not a polyline
        lambda r: {**r, "geometry": "!!not a polyline!!"},
        lambda r: {**r, "geometry": encode_polyline((Coordinates(41.0, -87.0),))},  # one point
        lambda r: _without("summary", r),
        lambda r: {**r, "summary": {"distance": -5, "duration": 10}},
        lambda r: {**r, "summary": {"distance": "far", "duration": 10}},
        lambda r: {**r, "summary": {"distance": True, "duration": 10}},
        lambda r: {**r, "segments": [{"distance": 1}]},
    ],
)
def test_a_route_that_cannot_be_read_is_an_external_error_not_a_crash(mutate):
    route = ors_route_payload(miles=50, hours=1)
    handler, _ = respond_with({"routes": [mutate(route)]})

    with pytest.raises(ExternalServiceError, match="unreadable route"):
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)


def test_an_infinite_duration_is_not_accepted():
    route = ors_route_payload(miles=50, hours=1)
    route["summary"]["duration"] = float("inf")  # Python's JSON writes and reads this as "Infinity"
    body = json.dumps({"routes": [route]}).encode()

    with pytest.raises(ExternalServiceError, match="unreadable route"):
        routes_service(lambda request: httpx.Response(200, content=body)).compute_routes(CHICAGO, INDIANAPOLIS, None)


# --- Directions: parsing --------------------------------------------------------------------------


def test_parses_distance_duration_geometry_and_description():
    handler, _ = respond_with(one_route(miles=100, hours=2, names=["I 65", "I 65", "US 52"]))

    (route,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert route.distance_m == pytest.approx(100 * 1609.344)
    assert route.duration_s == pytest.approx(7200)
    assert route.labels == ()
    assert route.description == "via I 65"  # the road with the most distance
    assert len(route.path) == 4
    assert route.encoded_polyline


def test_unnamed_roads_do_not_make_a_description():
    handler, _ = respond_with(one_route(names=["-", "-", ""]))

    (route,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert route.description is None


def test_keeps_ors_order_when_several_routes_come_back():
    payload = {
        "routes": [
            ors_route_payload(miles=40, hours=1.0, lng=-88.0),
            ors_route_payload(miles=44, hours=1.1, lng=-88.2),
            ors_route_payload(miles=50, hours=1.3, lng=-88.4),
        ]
    }
    handler, _ = respond_with(payload)

    routes = routes_service(handler).compute_routes(CHICAGO, JOLIET, None)

    assert [round(r.distance_m / 1609.344) for r in routes] == [40, 44, 50]
    assert len({r.encoded_polyline for r in routes}) == 3


def test_steps_become_consecutive_slices_of_the_route_geometry_and_the_arrive_step_is_dropped():
    handler, _ = respond_with(one_route(miles=90, hours=1.5, steps=3))

    (route,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    (leg,) = route.legs
    assert len(leg.steps) == 3  # the zero-length "arrive" step is gone
    assert all(len(step.path) == 2 for step in leg.steps)
    for earlier, later in zip(leg.steps, leg.steps[1:]):
        assert earlier.path[-1] == later.path[0]  # steps share their boundary point
    assert leg.steps[0].path[0] == route.path[0]
    assert leg.steps[-1].path[-1] == route.path[-1]
    assert leg.path == route.path
    assert leg.distance_m == pytest.approx(route.distance_m)
    assert leg.duration_s == pytest.approx(5400)
    assert leg.static_duration_s == leg.duration_s  # no traffic model
    assert [step.static_duration_s for step in leg.steps] == pytest.approx([1800, 1800, 1800])


def test_the_planner_timeline_uses_the_steps_and_matches_the_route_length():
    handler, _ = respond_with(one_route(miles=90, hours=1.5, steps=3))
    (route,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    segments, method = build_segments(route)

    assert method is EtaMethod.STEPS
    assert len(segments) == 3
    assert sum(segment.distance_m for segment in segments) == pytest.approx(route.distance_m)
    assert sum(segment.duration_s for segment in segments) == pytest.approx(route.duration_s)
    assert sum(path_length_m(segment.path) for segment in segments) == pytest.approx(route.distance_m, rel=0.01)


def _route_with_steps(steps):
    route = ors_route_payload(miles=90, hours=1.5, steps=3)
    route["segments"][0]["steps"] = steps
    return {"routes": [route]}


def _good_steps():
    return ors_route_payload(miles=90, hours=1.5, steps=3)["segments"][0]["steps"]


def _assert_falls_back_to_the_leg(payload):
    handler, _ = respond_with(payload)
    (route,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)
    (leg,) = route.legs
    assert leg.steps == ()
    assert leg.path == route.path  # the only segment still covers the whole route
    _, method = build_segments(route)
    assert method is EtaMethod.LEGS


def test_a_way_point_outside_the_geometry_drops_the_steps_but_keeps_the_leg():
    steps = _good_steps()
    steps[1]["way_points"] = [1, 99]
    _assert_falls_back_to_the_leg(_route_with_steps(steps))


def test_a_way_point_one_past_the_last_geometry_point_is_outside_the_geometry():
    steps = _good_steps()
    steps[2]["way_points"] = [2, 4]  # the geometry has four points: indexes 0 to 3
    _assert_falls_back_to_the_leg(_route_with_steps(steps))


@pytest.mark.parametrize(
    "bad",
    [[2, 1], [-1, 2], [1.0, 2.0], [True, 2], ["1", "2"], [1], [1, 2, 3], None, "1,2"],
)
def test_malformed_way_points_drop_the_steps_but_keep_the_leg(bad):
    steps = _good_steps()
    steps[0]["way_points"] = bad
    _assert_falls_back_to_the_leg(_route_with_steps(steps))


def test_a_step_missing_its_way_points_or_numbers_drops_the_steps():
    for field in ("way_points", "distance", "duration"):
        steps = _good_steps()
        del steps[1][field]
        _assert_falls_back_to_the_leg(_route_with_steps(steps))


def test_a_single_point_step_that_has_length_is_not_trusted():
    steps = _good_steps()
    steps[1]["way_points"] = [1, 1]  # a step that covers one point but claims 30 miles
    _assert_falls_back_to_the_leg(_route_with_steps(steps))


def _route_with_step_distances_scaled(factor):
    """Every step (and the totals) claim ``factor`` times the length the drawn geometry has."""
    steps = _good_steps()
    for step in steps:
        step["distance"] *= factor
    payload = _route_with_steps(steps)
    payload["routes"][0]["summary"]["distance"] *= factor
    payload["routes"][0]["segments"][0]["distance"] *= factor
    return payload


@pytest.mark.parametrize("factor", [1.06, 1.12, 1.2, 2.0])
def test_step_geometry_that_contradicts_the_step_distances_is_not_trusted(factor):
    _assert_falls_back_to_the_leg(_route_with_step_distances_scaled(factor))


@pytest.mark.parametrize("factor", [1.0, 1.02, 1.04])
def test_steps_slightly_off_from_the_geometry_are_still_used(factor):
    handler, _ = respond_with(_route_with_step_distances_scaled(factor))

    (route,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert len(route.legs[0].steps) == 3  # road length is a little longer than the drawn chord


def test_a_route_without_steps_still_has_a_whole_route_leg():
    route = ors_route_payload(miles=90, hours=1.5)
    del route["segments"][0]["steps"]
    handler, _ = respond_with({"routes": [route]})

    (parsed,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert parsed.legs[0].steps == ()
    assert parsed.legs[0].path == parsed.path
    assert build_segments(parsed)[1] is EtaMethod.LEGS


def test_a_route_without_segments_falls_back_to_route_level_timing():
    route = ors_route_payload(miles=90, hours=1.5)
    route["segments"] = []
    handler, _ = respond_with({"routes": [route]})

    (parsed,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert parsed.legs == ()
    assert parsed.description is None
    assert build_segments(parsed)[1] is EtaMethod.ROUTE


def test_several_segments_each_cover_their_own_part_of_the_geometry():
    # Not produced by this app (two waypoints give one segment) but the parser must stay correct.
    route = ors_route_payload(miles=90, hours=1.5, steps=4)
    steps = route["segments"][0]["steps"]
    half_distance = route["summary"]["distance"] / 2
    half_duration = route["summary"]["duration"] / 2
    route["segments"] = [
        {"distance": half_distance, "duration": half_duration, "steps": steps[:2]},
        {"distance": half_distance, "duration": half_duration, "steps": steps[2:]},
    ]
    handler, _ = respond_with({"routes": [route]})

    (parsed,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    first, second = parsed.legs
    assert first.path == parsed.path[:3]
    assert second.path == parsed.path[2:]
    assert len(first.steps) == 2 and len(second.steps) == 2  # the arrive step ends the second one
    assert build_segments(parsed)[1] is EtaMethod.STEPS


def test_a_segment_whose_steps_are_dropped_for_bad_geometry_keeps_its_own_part_of_the_path():
    route = ors_route_payload(miles=90, hours=1.5, steps=4)
    steps = route["segments"][0]["steps"]
    for step in steps[:2]:
        step["distance"] *= 2  # the first segment's steps contradict their geometry
    route["segments"] = [
        {"distance": steps[0]["distance"] + steps[1]["distance"], "duration": 2700.0, "steps": steps[:2]},
        {"distance": route["summary"]["distance"] / 2, "duration": 2700.0, "steps": steps[2:]},
    ]
    handler, _ = respond_with({"routes": [route]})

    (parsed,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    first, second = parsed.legs
    assert first.steps == ()
    assert first.path == parsed.path[:3]  # still known: where this segment sits in the geometry is not in doubt
    assert len(second.steps) == 2


def test_a_malformed_segment_among_several_leaves_that_leg_without_a_path():
    route = ors_route_payload(miles=90, hours=1.5, steps=4)
    steps = route["segments"][0]["steps"]
    steps[0]["way_points"] = "bad"
    route["segments"] = [
        {"distance": 1000.0, "duration": 100.0, "steps": steps[:2]},
        {"distance": 1000.0, "duration": 100.0, "steps": steps[2:]},
    ]
    handler, _ = respond_with({"routes": [route]})

    (parsed,) = routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert parsed.legs[0].path == ()  # unknown, and with several segments it cannot be guessed
    assert parsed.legs[0].steps == ()
    assert len(parsed.legs[1].steps) == 2
    assert build_segments(parsed)[1] is EtaMethod.ROUTE  # the planner's own consistency checks take over


def test_the_key_never_appears_in_logs_for_a_successful_or_failed_run(caplog):
    with caplog.at_level(logging.DEBUG):
        handler, _ = respond_with(one_route())
        routes_service(handler).compute_routes(CHICAGO, INDIANAPOLIS, None)
        bad, _ = respond_with({"routes": [{"geometry": "x"}]})
        with pytest.raises(ExternalServiceError):
            routes_service(bad).compute_routes(CHICAGO, INDIANAPOLIS, None)

    assert API_KEY not in caplog.text
