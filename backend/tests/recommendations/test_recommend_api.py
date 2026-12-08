"""POST /api/routes/recommend/ end to end.

The real view, serializers, route planner, weather service, risk rules and recommendation all run.
Only the network is replaced: Google (geocoding + routes) and Open-Meteo are answered by
``httpx.MockTransport`` in the providers' documented formats. The values are synthetic test data.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache

from apps.recommendations.services.trip_analysis_service import TripAnalysisService
from apps.routing.services.geocoding_service import GoogleGeocodingService
from apps.routing.services.google_routes_service import GoogleRoutesService
from apps.routing.services.route_planner_service import RoutePlannerService
from apps.weather.services.open_meteo_service import OpenMeteoService
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.services.weather_checkpoint_service import WeatherCheckpointService
from tests.helpers import geocode_payload, open_meteo_item, route_payload

URL = "/api/routes/recommend/"
API_KEY = "API-KEY-THAT-MUST-NEVER-BE-RETURNED"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TODAY_EPOCH = int(datetime(2026, 12, 8, tzinfo=UTC).timestamp())
DEPARTURE = NOW + timedelta(hours=3)

# The three routes run along different meridians, so a test can give each its own weather by longitude.
ROUTE_LNG = {"route-1": -100.0, "route-2": -100.3, "route-3": -100.6}
CALM_KMH = 8.0
MODERATE_KMH = 50.0  # 31 mph
NO_TRAVEL_KMH = 100.0  # 62 mph
HIGH_KMH = 64.4  # 40.0 mph

GEOCODES = {
    "Chicago, IL": geocode_payload("Chicago, IL, USA", 41.8781, -87.6298),
    "Denver, CO": geocode_payload("Denver, CO, USA", 39.7392, -104.9903),
}


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)


def three_routes(miles=300.0):
    return {
        "routes": [
            route_payload(miles=miles, hours=5.0, lng=-100.0, labels=("DEFAULT_ROUTE",), description="via I-80 W"),
            route_payload(miles=miles + 12, hours=5.4, lng=-100.3, labels=("DEFAULT_ROUTE_ALTERNATE",), description="via US-30 W"),
            route_payload(miles=miles + 30, hours=6.1, lng=-100.6, labels=("DEFAULT_ROUTE_ALTERNATE",), description="via I-70 W"),
        ]
    }


def route_of(longitude: float) -> str:
    return min(ROUTE_LNG, key=lambda r: abs(ROUTE_LNG[r] - longitude))


def open_meteo_by_route(captured=None, *, wind=None, snow=None):
    """Open-Meteo stand-in. ``wind`` / ``snow`` map route id -> value (or f(hour_index)); default is calm."""
    wind, snow = wind or {}, snow or {}

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        days = int(request.url.params["forecast_days"])
        longitudes = [float(v) for v in request.url.params["longitude"].split(",")]
        items = [
            open_meteo_item(TODAY_EPOCH, days * 24, wind=wind.get(route_of(lng), CALM_KMH), snow=snow.get(route_of(lng), 0.0))
            for lng in longitudes
        ]
        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    return handler


def install(monkeypatch, *, routes=None, open_meteo=None):
    def google(request: httpx.Request) -> httpx.Response:
        if request.url.host == "maps.googleapis.com":
            return httpx.Response(200, json=GEOCODES.get(request.url.params["address"], {"status": "ZERO_RESULTS", "results": []}))
        return httpx.Response(200, json=routes if routes is not None else three_routes())

    google_client = httpx.Client(transport=httpx.MockTransport(google))
    weather_client = httpx.Client(transport=httpx.MockTransport(open_meteo or open_meteo_by_route()))
    service = TripAnalysisService(
        RoutePlannerService(
            GoogleGeocodingService(API_KEY, timeout_seconds=5, client=google_client),
            GoogleRoutesService(API_KEY, timeout_seconds=5, client=google_client),
        ),
        WeatherCheckpointService(
            OpenMeteoService(timeout_seconds=5, client=weather_client),
            WeatherCacheService(ttl_seconds=60, cache=LocMemCache(f"rec-{uuid.uuid4()}", {})),
        ),
    )
    monkeypatch.setattr("apps.recommendations.views.build_trip_analysis_service", lambda: service)
    return service


def body(**overrides):
    payload = {
        "origin": "Chicago, IL",
        "destination": "Denver, CO",
        "departure_time": DEPARTURE.isoformat(),
        "checkpoint_interval_miles": 25,
        "load_weight_lb": 20_000,
    }
    payload.update(overrides)
    return payload


def post(client, payload):
    return client.post(URL, data=json.dumps(payload), content_type="application/json")


def routes_by_id(response):
    return {r["route_id"]: r for r in response.json()["routes"]}


# --- Contract --------------------------------------------------------------------------------------------------------


def test_returns_routes_with_weather_risk_summary_and_verdict_plus_one_recommendation(client, monkeypatch):
    install(monkeypatch)

    response = post(client, body())

    assert response.status_code == 200
    data = response.json()
    assert {
        "origin", "destination", "departure_time", "checkpoint_interval_miles", "returned_route_count", "notices",
        "routes", "load_weight_lb", "weather", "recommendation",
    } <= set(data)  # fmt: skip
    assert data["returned_route_count"] == 3 and data["load_weight_lb"] == 20_000
    for route in data["routes"]:
        assert {"route_id", "name", "distance_miles", "duration_seconds", "encoded_polyline", "checkpoints", "risk_summary", "verdict"} <= set(route)
        assert set(route["verdict"]) == {"status", "rank", "reason"}
        assert route["risk_summary"]["route_id"] == route["route_id"]
        for checkpoint in route["checkpoints"]:
            assert {"checkpoint_id", "latitude", "longitude", "distance_from_origin_miles", "arrival_time", "weather", "risk"} <= set(checkpoint)
            assert {"status", "forecast_time", "wind_mph", "rain_inches_per_hour", "snow_inches_per_hour", "unavailable_reason"} == set(checkpoint["weather"])
            assert {"assessed", "level", "hazards", "governing_hazards", "explanation", "represented_from_miles", "represented_to_miles"} == set(checkpoint["risk"])
    assert set(data["recommendation"]) == {"status", "recommended_route_id", "message", "deciding_factor", "caveats"}
    assert data["weather"]["source"]["license"] == "CC BY 4.0"
    assert data["weather"]["unavailable_count"] == 0 and data["weather"]["available_count"] == sum(len(r["checkpoints"]) for r in data["routes"])


def test_the_weather_is_for_each_checkpoints_own_arrival_time(client, monkeypatch):
    install(monkeypatch)

    first = routes_by_id(post(client, body()))["route-1"]["checkpoints"]

    for checkpoint in (first[0], first[-1]):
        arrival = datetime.fromisoformat(checkpoint["arrival_time"].replace("Z", "+00:00"))
        forecast = datetime.fromisoformat(checkpoint["weather"]["forecast_time"].replace("Z", "+00:00"))
        assert abs(forecast - arrival) <= timedelta(minutes=30)
    assert first[0]["weather"]["forecast_time"] != first[-1]["weather"]["forecast_time"]
    assert first[0]["weather"]["wind_mph"] == pytest.approx(CALM_KMH / 1.609344, abs=0.001)


def test_all_routes_are_checked_with_one_batched_weather_request(client, monkeypatch):
    captured: list[httpx.Request] = []
    install(monkeypatch, open_meteo=open_meteo_by_route(captured))

    post(client, body())

    assert len(captured) == 1  # every checkpoint of all three routes, one provider call


def test_calm_weather_recommends_the_quickest_route(client, monkeypatch):
    install(monkeypatch)

    data = post(client, body()).json()

    recommendation = data["recommendation"]
    assert recommendation["status"] == "recommended" and recommendation["recommended_route_id"] == "route-1"
    assert "matches Route 2 on risk and is quicker" in recommendation["deciding_factor"]
    routes = {r["route_id"]: r for r in data["routes"]}
    assert [routes[f"route-{i}"]["verdict"]["rank"] for i in (1, 2, 3)] == [1, 2, 3]
    assert routes["route-1"]["verdict"]["status"] == "recommended"
    assert routes["route-2"]["verdict"]["status"] == "alternative"
    summary = routes["route-1"]["risk_summary"]
    assert summary["low_miles"] == pytest.approx(summary["total_distance_miles"], abs=0.01)
    assert summary["average_risk"] == 1.0 and summary["weather_complete"] is True


# --- Risk changes the recommendation ----------------------------------------------------------------------------------


def test_a_windy_fastest_route_loses_to_a_calmer_slower_one(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind={"route-1": MODERATE_KMH}))

    data = post(client, body()).json()
    routes = {r["route_id"]: r for r in data["routes"]}

    assert data["recommendation"]["recommended_route_id"] == "route-2"
    # Route 1 is the quickest overall, so the reason it lost must be its risk, and it must say so.
    assert "average risk" in routes["route-1"]["verdict"]["reason"]
    assert "matches Route 3 on risk and is quicker" in data["recommendation"]["deciding_factor"]
    assert "Route 1 is quicker but ranks lower: same Severe and High-risk miles as Route 2 but a higher average risk" in data["recommendation"]["message"]
    summary = routes["route-1"]["risk_summary"]
    assert summary["moderate_miles"] == pytest.approx(summary["total_distance_miles"], abs=0.01)
    assert summary["average_risk"] == 2.0


def test_snow_on_one_route_is_ranked_by_severe_miles(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(snow={"route-1": 2.54 * 2.5}))  # 2.5 in/h = Severe

    data = post(client, body()).json()

    assert data["recommendation"]["recommended_route_id"] == "route-2"
    # The fastest route was set aside for its Severe miles; the message must say so, not only how Route 2 beat Route 3.
    assert "Route 1 is quicker but ranks lower: more Severe-risk miles than Route 2" in data["recommendation"]["message"]
    route_1 = routes_by_id(post(client, body()))["route-1"]
    assert route_1["risk_summary"]["severe_miles"] > 0
    assert route_1["checkpoints"][0]["risk"]["governing_hazards"] == ["snow"]


def test_a_no_travel_route_is_unavailable_and_another_is_recommended(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind={"route-1": NO_TRAVEL_KMH}))

    response = post(client, body())

    routes = routes_by_id(response)
    assert routes["route-1"]["verdict"]["status"] == "unsafe" and routes["route-1"]["verdict"]["rank"] is None
    assert routes["route-1"]["risk_summary"]["contains_no_travel"] is True
    assert routes["route-1"]["risk_summary"]["no_travel_miles"] > 0
    assert response.json()["recommendation"]["recommended_route_id"] == "route-2"


def test_when_every_route_is_no_travel_the_answer_is_no_safe_route(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind=dict.fromkeys(ROUTE_LNG, NO_TRAVEL_KMH)))

    data = post(client, body()).json()

    recommendation = data["recommendation"]
    assert recommendation["status"] == "no_safe_route"
    assert recommendation["recommended_route_id"] is None
    assert recommendation["message"].startswith("No safe route")
    assert all(r["verdict"]["status"] == "unsafe" for r in data["routes"])


def test_load_weight_changes_the_analysis(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind=dict.fromkeys(ROUTE_LNG, HIGH_KMH)))

    light = routes_by_id(post(client, body(load_weight_lb=20_000)))["route-1"]["risk_summary"]
    heavy = routes_by_id(post(client, body(load_weight_lb=45_000)))["route-1"]["risk_summary"]

    assert light["high_miles"] > 250 and light["severe_miles"] == 0
    assert heavy["severe_miles"] > 250 and heavy["high_miles"] == 0


def test_a_heavy_load_in_strong_wind_is_no_travel_where_a_light_load_is_not(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind=dict.fromkeys(ROUTE_LNG, 80.5)))  # 50 mph

    light = post(client, body(load_weight_lb=25_000)).json()
    heavy = post(client, body(load_weight_lb=35_000)).json()

    assert light["recommendation"]["status"] == "recommended"
    assert heavy["recommendation"]["status"] == "no_safe_route"
    wind = heavy["routes"][0]["checkpoints"][0]["risk"]["hazards"][0]
    assert wind["weather_level"]["key"] == "severe" and wind["level"]["key"] == "no_travel"
    assert wind["load_rule"]["id"] == "wind_45_54_over_30000_lb"


# --- Missing forecasts ------------------------------------------------------------------------------------------------------


def test_a_route_with_no_forecast_is_not_assessed_and_not_recommended(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind={"route-1": None}))  # Open-Meteo has no wind values there

    data = post(client, body()).json()

    routes = {r["route_id"]: r for r in data["routes"]}
    assert routes["route-1"]["verdict"]["status"] == "not_assessed"
    assert routes["route-1"]["risk_summary"]["average_risk"] is None
    assert routes["route-1"]["risk_summary"]["unknown_miles"] == pytest.approx(routes["route-1"]["risk_summary"]["total_distance_miles"], abs=0.01)
    assert routes["route-1"]["checkpoints"][0]["risk"]["level"] is None
    assert routes["route-1"]["checkpoints"][0]["weather"]["unavailable_reason"] == "missing_data"
    assert data["recommendation"]["recommended_route_id"] == "route-2"
    assert data["weather"]["unavailable_count"] == len(routes["route-1"]["checkpoints"])


def test_gaps_in_a_recommended_routes_forecast_are_a_caveat_not_a_surprise(client, monkeypatch):
    install(monkeypatch, open_meteo=open_meteo_by_route(wind={"route-1": lambda hour: None if hour == 16 else CALM_KMH}))

    data = post(client, body()).json()

    route_1 = routes_by_id(post(client, body()))["route-1"]
    assert 0 < route_1["risk_summary"]["unknown_miles"] < route_1["risk_summary"]["total_distance_miles"]
    assert route_1["risk_summary"]["weather_complete"] is False
    assert data["recommendation"]["recommended_route_id"] == "route-1"
    assert len(data["recommendation"]["caveats"]) == 1 and data["recommendation"]["caveats"][0].startswith("Route 1: no weather forecast for")


# --- Validation and failures ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,field",
    [
        ({"load_weight_lb": None}, "load_weight_lb"),
        ({"load_weight_lb": -5}, "load_weight_lb"),
        ({"load_weight_lb": 250_000}, "load_weight_lb"),
        ({"load_weight_lb": "heavy"}, "load_weight_lb"),
        ({"origin": ""}, "origin"),
        ({"checkpoint_interval_miles": 15}, "checkpoint_interval_miles"),
        ({"departure_time": "tomorrow"}, "departure_time"),
        ({"departure_time": (NOW - timedelta(hours=2)).isoformat()}, "departure_time"),
    ],
)
def test_invalid_input_is_a_400_naming_the_field(client, monkeypatch, overrides, field):
    install(monkeypatch)

    response = post(client, body(**overrides))

    assert response.status_code == 400
    assert field in response.json()["error"]["details"]


def test_the_load_weight_is_required_and_never_defaulted(client, monkeypatch):
    install(monkeypatch)
    payload = body()
    del payload["load_weight_lb"]

    response = post(client, payload)

    assert response.status_code == 400 and "load_weight_lb" in response.json()["error"]["details"]


def test_a_weather_provider_timeout_is_a_504_with_no_partial_result(client, monkeypatch):
    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    install(monkeypatch, open_meteo=slow)

    response = post(client, body())

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "upstream_timeout"
    assert "routes" not in response.json() and "recommendation" not in response.json()


def test_a_weather_rate_limit_is_a_503(client, monkeypatch):
    install(monkeypatch, open_meteo=lambda request: httpx.Response(429, json={"error": True, "reason": "Too many requests"}))

    assert post(client, body()).status_code == 503


def test_an_unknown_address_is_a_422_before_any_weather_is_requested(client, monkeypatch):
    captured: list[httpx.Request] = []
    install(monkeypatch, open_meteo=open_meteo_by_route(captured))

    response = post(client, body(destination="zzzz nowhere"))

    assert response.status_code == 422 and response.json()["error"]["code"] == "location_not_found"
    assert captured == []


def test_no_drivable_route_is_a_422(client, monkeypatch):
    install(monkeypatch, routes={})

    response = post(client, body())

    assert response.status_code == 422 and response.json()["error"]["code"] == "route_not_found"


def test_a_missing_google_key_is_a_503_not_a_crash(client, settings):
    settings.GOOGLE_ROUTES_API_KEY = ""
    settings.GOOGLE_GEOCODING_API_KEY = ""

    response = post(client, body())

    assert response.status_code == 503 and response.json()["error"]["code"] == "service_not_configured"


def test_the_api_key_never_appears_in_a_response(client, monkeypatch):
    install(monkeypatch)

    assert API_KEY not in post(client, body()).content.decode()


def test_non_json_bodies_are_rejected_and_get_is_not_allowed(client):
    assert client.post(URL, data="x=1", content_type="application/x-www-form-urlencoded").status_code == 415
    assert client.get(URL).status_code == 405


def test_the_risk_scales_behind_the_levels_are_returned_for_legends(client, monkeypatch):
    from apps.risk.services.weather_risk_service import RAIN_SCALE, SNOW_SCALE, WIND_SCALE

    install(monkeypatch)

    scales = post(client, body()).json()["risk_scales"]

    assert set(scales) == {"wind", "rain", "snow"}
    assert scales["wind"]["unit"] == "mph" and scales["rain"]["unit"] == "in/h" and scales["snow"]["unit"] == "in/h"
    for scale in (WIND_SCALE, RAIN_SCALE, SNOW_SCALE):
        ranges = scales[scale.hazard.value]["ranges"]
        assert list(ranges) == ["low", "moderate", "high", "severe", "no_travel"]
        assert ranges == {level.key: text for level, text in scale.ranges.items()}
    assert scales["wind"]["ranges"]["high"] == "35 to 44 mph"
    assert scales["rain"]["ranges"]["no_travel"] == "over 1.00 in/h"
