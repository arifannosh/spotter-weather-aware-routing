"""The two planning endpoints with OpenRouteService as the provider, end to end.

The real views, serializers, route planner, weather service, risk rules and recommendation all run.
Only the network is replaced (``httpx.MockTransport``) with ORS's documented formats and SYNTHETIC
values, so this proves the wiring and the single-route behaviour, not what live ORS answers look like.
"""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from io import StringIO

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.recommendations.services.trip_analysis_service import TripAnalysisService
from apps.routing.dependencies import OPENROUTESERVICE_NOTICE
from apps.routing.services.openrouteservice_service import (
    OpenRouteServiceGeocodingService,
    OpenRouteServiceRoutesService,
)
from apps.routing.services.route_planner_service import RoutePlannerService
from apps.weather.services.open_meteo_service import OpenMeteoService
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.services.weather_checkpoint_service import WeatherCheckpointService
from tests.helpers import ORS_REAL_403_BODY, open_meteo_item, ors_route_payload, pelias_payload

API_KEY = "ORS-KEY-THAT-MUST-NEVER-BE-RETURNED"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TODAY_EPOCH = int(datetime(2026, 12, 8, tzinfo=UTC).timestamp())
DEPARTURE = NOW + timedelta(hours=3)

PLACES = {
    "Chicago, IL": pelias_payload("Chicago, IL, USA", 41.8781, -87.6298),
    "Joliet, IL": pelias_payload("Joliet, IL, USA", 41.5250, -88.0817),
    "Indianapolis, IN": pelias_payload("Indianapolis, IN, USA", 39.7684, -86.1581),
}


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)


def ors_planner(directions) -> RoutePlannerService:
    """A planner built exactly as ``build_openrouteservice_route_planner`` builds it, over a fake network."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/pelias/"):
            text = request.url.params["text"]
            return httpx.Response(200, json=PLACES.get(text, {"type": "FeatureCollection", "features": []}))
        return directions(request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return RoutePlannerService(
        OpenRouteServiceGeocodingService(API_KEY, timeout_seconds=5, client=client),
        OpenRouteServiceRoutesService(API_KEY, timeout_seconds=5, client=client),
        provider_notices=(OPENROUTESERVICE_NOTICE,),
    )


def answering(payload, status=200):
    return lambda request: httpx.Response(status, json=payload)


def install(monkeypatch, directions):
    planner = ors_planner(directions)
    monkeypatch.setattr("apps.routing.views.build_route_planner", lambda: planner)
    monkeypatch.setattr(
        "apps.routing.management.commands.check_openrouteservice_integration.build_openrouteservice_route_planner",
        lambda: planner,
    )

    def open_meteo(request: httpx.Request) -> httpx.Response:
        days = int(request.url.params["forecast_days"])
        count = len(request.url.params["longitude"].split(","))
        items = [open_meteo_item(TODAY_EPOCH, days * 24, wind=8.0) for _ in range(count)]
        return httpx.Response(200, json=items if count > 1 else items[0])

    service = TripAnalysisService(
        planner,
        WeatherCheckpointService(
            OpenMeteoService(timeout_seconds=5, client=httpx.Client(transport=httpx.MockTransport(open_meteo))),
            WeatherCacheService(ttl_seconds=60, cache=LocMemCache(f"ors-{uuid.uuid4()}", {})),
        ),
    )
    monkeypatch.setattr("apps.recommendations.views.build_trip_analysis_service", lambda: service)
    return planner


def body(destination="Indianapolis, IN", **overrides):
    payload = {
        "origin": "Chicago, IL",
        "destination": destination,
        "departure_time": DEPARTURE.isoformat(),
        "checkpoint_interval_miles": 25,
        "load_weight_lb": 20_000,
    }
    payload.update(overrides)
    return payload


def post(client, url, payload):
    return client.post(url, data=json.dumps(payload), content_type="application/json")


ALTERNATIVES = "/api/routes/alternatives/"
RECOMMEND = "/api/routes/recommend/"


def single_route():
    return {"routes": [ors_route_payload(miles=180.0, hours=3.0, start_lat=39.77, lng=-87.0, names=["I 65", "I 65", "I 65"])]}


def three_short_routes():
    return {
        "routes": [
            ors_route_payload(miles=35.0, hours=0.7, start_lat=41.5, lng=-88.0, names=["I 55"] * 3),
            ors_route_payload(miles=38.0, hours=0.8, start_lat=41.5, lng=-88.2, names=["US 6"] * 3),
            ors_route_payload(miles=42.0, hours=0.95, start_lat=41.5, lng=-88.4, names=["IL 53"] * 3),
        ]
    }


# --- Alternatives endpoint ------------------------------------------------------------------------


def test_a_long_trip_returns_one_route_with_honest_notices(client, monkeypatch):
    install(monkeypatch, answering(single_route()))

    response = post(client, ALTERNATIVES, body())

    assert response.status_code == 200
    data = response.json()
    assert data["returned_route_count"] == 1 and data["requested_route_count"] == 3
    assert len(data["routes"]) == 1 and data["routes"][0]["route_id"] == "route-1"
    assert any("returned 1 distinct route option" in notice for notice in data["notices"])
    assert OPENROUTESERVICE_NOTICE in data["notices"]
    route = data["routes"][0]
    assert route["summary"] == "via I 65"
    assert route["labels"] == []
    assert route["eta_method"] == "steps"
    assert route["checkpoints"][-1]["distance_to_next_miles"] is None
    assert data["origin"]["formatted_address"] == "Chicago, IL, USA"
    assert data["origin"]["partial_match"] is False


def test_a_short_trip_returns_up_to_three_routes_and_still_carries_the_no_traffic_notice(client, monkeypatch):
    asked: list[dict] = []

    def directions(request):
        asked.append(json.loads(request.content))
        return httpx.Response(200, json=three_short_routes())

    install(monkeypatch, directions)

    data = post(client, ALTERNATIVES, body(destination="Joliet, IL")).json()

    assert asked[0]["alternative_routes"] == {"target_count": 3}
    assert data["returned_route_count"] == 3
    assert data["notices"] == [OPENROUTESERVICE_NOTICE]


def test_unknown_address_is_a_422(client, monkeypatch):
    install(monkeypatch, answering(single_route()))

    response = post(client, ALTERNATIVES, body(destination="Nowhereville"))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "location_not_found"
    assert "destination" in response.json()["error"]["message"]


def test_a_rejected_key_is_a_502_that_reveals_nothing(client, monkeypatch, caplog):
    install(monkeypatch, answering(ORS_REAL_403_BODY, status=403))

    with caplog.at_level(logging.DEBUG):
        response = post(client, ALTERNATIVES, body())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "external_service_error"
    assert API_KEY not in response.content.decode()
    assert API_KEY not in caplog.text


def test_no_route_is_a_422(client, monkeypatch):
    install(monkeypatch, answering({"error": {"code": 2009, "message": "Route could not be found"}}, status=404))

    response = post(client, ALTERNATIVES, body())

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "route_not_found"


def test_the_endpoint_says_service_not_configured_when_ors_is_selected_without_a_key(client, settings):
    settings.ROUTING_PROVIDER = "openrouteservice"
    settings.OPENROUTESERVICE_API_KEY = ""

    response = post(client, ALTERNATIVES, body())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_not_configured"
    assert "OPENROUTESERVICE_API_KEY" in response.json()["error"]["message"]


# --- Recommendation endpoint with one route ------------------------------------------------------


def test_the_recommendation_works_with_a_single_route_and_keeps_the_notices(client, monkeypatch):
    install(monkeypatch, answering(single_route()))

    response = post(client, RECOMMEND, body())

    assert response.status_code == 200
    data = response.json()
    assert data["returned_route_count"] == 1
    assert data["recommendation"]["status"] == "recommended"
    assert data["recommendation"]["recommended_route_id"] == "route-1"
    assert data["routes"][0]["verdict"]["status"] == "recommended"
    assert OPENROUTESERVICE_NOTICE in data["notices"]
    assert data["weather"]["unavailable_count"] == 0
    assert API_KEY not in response.content.decode()


# --- Live-check command ---------------------------------------------------------------------------


def test_the_check_command_summarises_a_run_without_printing_the_key(monkeypatch):
    install(monkeypatch, answering(single_route()))
    out = StringIO()

    call_command("check_openrouteservice_integration", origin="Chicago, IL", destination="Indianapolis, IN", stdout=out)

    text = out.getvalue()
    assert "Routes returned: 1" in text
    assert "route-1" in text and "ETA method 'steps'" in text and "via I 65" in text
    assert "via via" not in text  # the road description already starts with "via"
    assert "no live traffic" in text  # the notice is shown here too
    assert "OpenRouteService responded and was parsed successfully." in text
    assert API_KEY not in text


def test_the_check_command_fails_clearly_when_the_key_is_missing(settings):
    settings.OPENROUTESERVICE_API_KEY = ""

    with pytest.raises(CommandError, match=r"\[service_not_configured\].*OPENROUTESERVICE_API_KEY"):
        call_command("check_openrouteservice_integration")


def test_the_check_command_reports_a_provider_failure_with_its_code(monkeypatch):
    install(monkeypatch, answering({"routes": []}))

    with pytest.raises(CommandError, match=r"\[route_not_found\]"):
        call_command("check_openrouteservice_integration")


def test_the_google_check_command_ignores_the_provider_setting(settings):
    settings.ROUTING_PROVIDER = "openrouteservice"
    settings.OPENROUTESERVICE_API_KEY = "ors-key"
    settings.GOOGLE_ROUTES_API_KEY = ""
    settings.GOOGLE_GEOCODING_API_KEY = ""

    with pytest.raises(CommandError, match=r"\[service_not_configured\].*GOOGLE_ROUTES_API_KEY"):
        call_command("check_google_integration")
