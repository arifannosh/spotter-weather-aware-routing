import json
from datetime import timedelta
from io import StringIO

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.routing.services.geocoding_service import GoogleGeocodingService
from apps.routing.services.google_routes_service import GoogleRoutesService
from apps.routing.services.route_planner_service import RoutePlannerService
from tests.helpers import geocode_payload, route_payload

URL = "/api/routes/alternatives/"
API_KEY = "API-KEY-THAT-MUST-NEVER-BE-RETURNED"

GEOCODES = {
    "Chicago, IL": geocode_payload("Chicago, IL, USA", 41.8781, -87.6298),
    "Denver, CO": geocode_payload("Denver, CO, USA", 39.7392, -104.9903),
}


def three_routes(miles=300.0):
    return {
        "routes": [
            route_payload(miles=miles, hours=5.0, lng=-100.0, labels=("DEFAULT_ROUTE",), description="via I-80 W"),
            route_payload(miles=miles + 12, hours=5.4, lng=-100.3, labels=("DEFAULT_ROUTE_ALTERNATE",), description="via US-30 W"),
            route_payload(miles=miles + 30, hours=6.1, lng=-100.6, labels=("DEFAULT_ROUTE_ALTERNATE",), description="via I-70 W"),
        ]
    }


def install_planner(monkeypatch, *, routes_handler):
    """Real view + serializers + services; only the network is replaced by httpx.MockTransport."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "maps.googleapis.com":
            payload = GEOCODES.get(request.url.params["address"], {"status": "ZERO_RESULTS", "results": []})
            return httpx.Response(200, json=payload)
        return routes_handler(request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    planner = RoutePlannerService(
        GoogleGeocodingService(API_KEY, timeout_seconds=5, client=client),
        GoogleRoutesService(API_KEY, timeout_seconds=5, client=client),
    )
    monkeypatch.setattr("apps.routing.views.build_route_planner", lambda: planner)
    monkeypatch.setattr("apps.routing.management.commands.check_google_integration.build_google_route_planner", lambda: planner)
    return planner


def routes_returning(payload, status=200):
    return lambda request: httpx.Response(status, json=payload)


def body(**overrides):
    payload = {
        "origin": "Chicago, IL",
        "destination": "Denver, CO",
        "departure_time": (timezone.now() + timedelta(hours=3)).isoformat(),
        "checkpoint_interval_miles": 25,
    }
    payload.update(overrides)
    return payload


def post(client, payload):
    return client.post(URL, data=json.dumps(payload), content_type="application/json")


# --- Success contract ---------------------------------------------------------------------------


def test_returns_three_routes_with_geometry_distance_duration_and_checkpoints(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))

    response = post(client, body())

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {
        "origin",
        "destination",
        "departure_time",
        "checkpoint_interval_miles",
        "requested_route_count",
        "returned_route_count",
        "notices",
        "routes",
    }
    assert data["returned_route_count"] == 3 and data["requested_route_count"] == 3
    assert data["notices"] == []
    assert data["origin"]["formatted_address"] == "Chicago, IL, USA"
    assert data["origin"]["partial_match"] is False
    assert [r["route_id"] for r in data["routes"]] == ["route-1", "route-2", "route-3"]

    route = data["routes"][0]
    assert set(route) == {
        "route_id", "name", "summary", "labels", "distance_miles", "duration_seconds",
        "arrival_time", "eta_method", "encoded_polyline", "legs", "checkpoints",
    }  # fmt: skip
    assert route["summary"] == "via I-80 W"
    assert route["labels"] == ["DEFAULT_ROUTE"]
    assert route["distance_miles"] == pytest.approx(300.0, abs=0.01)
    assert route["duration_seconds"] == 18000
    assert route["eta_method"] == "steps"
    assert route["encoded_polyline"]
    assert route["legs"][0]["steps"] and "distance_miles" in route["legs"][0]["steps"][0]


def test_checkpoints_follow_the_documented_contract(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes(miles=300.0)))

    data = post(client, body(checkpoint_interval_miles=25)).json()

    checkpoints = data["routes"][0]["checkpoints"]
    assert len(checkpoints) == 12  # 25, 50, ... 300 (destination included once)
    first, last = checkpoints[0], checkpoints[-1]
    assert set(first) == {
        "checkpoint_id", "route_id", "latitude", "longitude",
        "distance_from_origin_miles", "distance_to_next_miles", "arrival_time",
    }  # fmt: skip
    assert first["checkpoint_id"] == "route-1-cp-1" and first["route_id"] == "route-1"
    assert first["distance_from_origin_miles"] == 25.0 and first["distance_to_next_miles"] == 25.0
    assert last["distance_from_origin_miles"] == pytest.approx(300.0, abs=0.01)
    assert last["distance_to_next_miles"] is None
    assert first["arrival_time"].endswith("Z")
    assert last["arrival_time"] == data["routes"][0]["arrival_time"]
    assert [c["distance_from_origin_miles"] for c in checkpoints] == sorted(c["distance_from_origin_miles"] for c in checkpoints)


@pytest.mark.parametrize("interval,expected", [(10, 30), (25, 12), (50, 6)])
def test_changing_the_interval_regenerates_the_checkpoints(client, monkeypatch, interval, expected):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes(miles=300.0)))

    data = post(client, body(checkpoint_interval_miles=interval)).json()

    assert all(len(r["checkpoints"]) >= expected for r in data["routes"])
    assert len(data["routes"][0]["checkpoints"]) == expected


def test_a_single_route_is_returned_honestly_with_a_notice(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning({"routes": [three_routes()["routes"][0]]}))

    data = post(client, body()).json()

    assert data["returned_route_count"] == 1
    assert len(data["routes"]) == 1
    assert "No additional routes were generated" in data["notices"][0]


def test_arrival_times_reflect_the_requested_departure_time(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))
    departure = timezone.now() + timedelta(days=2)

    data = post(client, body(departure_time=departure.isoformat())).json()

    arrival = data["routes"][0]["arrival_time"].replace("Z", "+00:00")
    elapsed = timezone.datetime.fromisoformat(arrival) - departure
    assert elapsed == pytest.approx(timedelta(hours=5), abs=timedelta(seconds=2))


def test_the_api_key_never_appears_in_a_response(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))

    assert API_KEY not in post(client, body()).content.decode()


# --- Error handling ---------------------------------------------------------------------------


def test_invalid_input_returns_400_with_field_details(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))

    response = post(client, {"origin": "", "checkpoint_interval_miles": 15})

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert {"origin", "destination", "departure_time", "checkpoint_interval_miles"} <= set(error["details"])


def test_non_json_bodies_are_rejected(client):
    response = client.post(URL, data="origin=x", content_type="application/x-www-form-urlencoded")

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"


def test_get_is_not_allowed(client):
    assert client.get(URL).status_code == 405


def test_unknown_address_is_a_422_naming_the_field(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))

    response = post(client, body(destination="zzzz nowhere"))

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "location_not_found"
    assert "destination" in error["message"]


def test_no_drivable_route_is_a_422(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning({}))

    response = post(client, body())

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "route_not_found"


def test_same_origin_and_destination_is_a_422(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))

    response = post(client, body(destination="Chicago, IL"))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "same_origin_destination"


def test_provider_failure_is_a_502(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning({"error": {"message": "boom"}}, status=500))

    response = post(client, body())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "external_service_error"
    assert "boom" not in response.content.decode()


def test_provider_timeout_is_a_504(client, monkeypatch):
    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    install_planner(monkeypatch, routes_handler=slow)

    response = post(client, body())

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "upstream_timeout"


def test_provider_rate_limit_is_a_503(client, monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning({}, status=429))

    response = post(client, body())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "upstream_rate_limited"


def test_missing_api_key_is_a_503_not_a_crash(client, settings):
    settings.GOOGLE_ROUTES_API_KEY = ""
    settings.GOOGLE_GEOCODING_API_KEY = ""

    response = post(client, body())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_not_configured"


# --- Live-check command ---------------------------------------------------------------------------


def test_smoke_command_summarises_a_successful_run(monkeypatch):
    install_planner(monkeypatch, routes_handler=routes_returning(three_routes()))
    out = StringIO()

    call_command("check_google_integration", origin="Chicago, IL", destination="Denver, CO", stdout=out)

    text = out.getvalue()
    assert "Routes returned: 3" in text
    assert "route-1" in text and "ETA method 'steps'" in text
    assert API_KEY not in text


def test_smoke_command_fails_clearly_when_the_key_is_missing(settings):
    settings.GOOGLE_ROUTES_API_KEY = ""
    settings.GOOGLE_GEOCODING_API_KEY = ""

    with pytest.raises(CommandError, match="service_not_configured"):
        call_command("check_google_integration")
