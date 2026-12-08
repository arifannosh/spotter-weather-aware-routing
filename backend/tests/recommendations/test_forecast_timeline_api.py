"""POST /api/routes/forecast-timeline/ end to end.

The real view, serializers, weather service, risk rules and recommendation run. Only the network is replaced:
Open-Meteo is answered by ``httpx.MockTransport`` in its documented format (synthetic values). Google is not
involved at all, which is part of what is tested: shifting a departure must not need the Google key.
"""

import gzip
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache

from apps.core.exceptions import ServiceNotConfiguredError
from apps.recommendations.dependencies import build_forecast_timeline_service, build_trip_analysis_service
from apps.recommendations.services.forecast_timeline_service import ForecastTimelineService
from apps.weather.services.open_meteo_service import OpenMeteoService
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.services.weather_checkpoint_service import WeatherCheckpointService
from tests.helpers import open_meteo_item

URL = "/api/routes/forecast-timeline/"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TODAY_EPOCH = int(datetime(2026, 12, 8, tzinfo=UTC).timestamp())
DEPARTURE = NOW + timedelta(hours=3)  # 15:00 UTC
CALM_KMH = 8.0
STORM_KMH = 100.0  # 62 mph: No Travel for any load
ROUTE_LNG = {"route-1": -100.0, "route-2": -100.3}


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)


def iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def checkpoint(route_number: int, index: int, distance: float, *, base=DEPARTURE):
    return {
        "checkpoint_id": f"route-{route_number}-cp-{index}",
        "latitude": 35.0 + distance / 100,
        "longitude": ROUTE_LNG[f"route-{route_number}"],
        "distance_from_origin_miles": distance,
        "arrival_time": iso(base + timedelta(minutes=3.6 * distance)),  # 100 mi takes 6 h
    }


def route(number: int, *, name=None, duration_s=21_600.0, distances=(25.0, 50.0, 75.0, 100.0), base=DEPARTURE):
    checkpoints = [checkpoint(number, i, d, base=base) for i, d in enumerate(distances, start=1)]
    return {
        "route_id": f"route-{number}",
        "name": name or f"Route {number}",
        "duration_seconds": duration_s,
        "arrival_time": checkpoints[-1]["arrival_time"],
        "checkpoints": checkpoints,
    }


def body(**overrides):
    payload = {"load_weight_lb": 20_000, "routes": [route(1), route(2, duration_s=23_400.0)]}
    payload.update(overrides)
    return payload


def post(client, payload, **extra):
    return client.post(URL, data=json.dumps(payload), content_type="application/json", **extra)


def open_meteo_by_route(captured=None, *, wind=None):
    """Open-Meteo stand-in. ``wind`` maps route id -> km/h or f(hour_index); default calm."""
    wind = wind or {}

    def route_of(longitude: float) -> str:
        return min(ROUTE_LNG, key=lambda r: abs(ROUTE_LNG[r] - longitude))

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        days = int(request.url.params["forecast_days"])
        longitudes = [float(v) for v in request.url.params["longitude"].split(",")]
        items = [open_meteo_item(TODAY_EPOCH, days * 24, wind=wind.get(route_of(lng), CALM_KMH)) for lng in longitudes]
        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    return handler


def install(monkeypatch, handler=None):
    http = httpx.Client(transport=httpx.MockTransport(handler or open_meteo_by_route()))
    weather = WeatherCheckpointService(
        OpenMeteoService(timeout_seconds=5, client=http),
        WeatherCacheService(ttl_seconds=60, cache=LocMemCache(f"timeline-{uuid.uuid4()}", {})),
    )
    monkeypatch.setattr("apps.recommendations.views.build_forecast_timeline_service", lambda: ForecastTimelineService(weather))


def step_route(step, route_id):
    return next(r for r in step["routes"] if r["route_id"] == route_id)


# --- Contract ----------------------------------------------------------------------------------------------------------


def test_returns_one_step_per_hour_from_zero_to_48_by_default(client, monkeypatch):
    install(monkeypatch)

    response = post(client, body())

    assert response.status_code == 200
    data = response.json()
    assert [s["offset_hours"] for s in data["steps"]] == list(range(49))
    assert data["load_weight_lb"] == 20_000
    assert data["weather"]["source"] == {"name": "Open-Meteo", "url": "https://open-meteo.com/", "license": "CC BY 4.0"}
    assert "travel times" in data["travel_times_note"] and "not modelled" in data["travel_times_note"]


def test_every_step_has_each_route_with_checkpoints_summary_verdict_and_one_recommendation(client, monkeypatch):
    install(monkeypatch)

    step = post(client, body(max_offset_hours=2)).json()["steps"][1]

    assert set(step) == {"offset_hours", "routes", "recommendation"}
    assert [r["route_id"] for r in step["routes"]] == ["route-1", "route-2"]
    for shifted in step["routes"]:
        assert set(shifted) == {"route_id", "arrival_time", "risk_summary", "verdict", "checkpoints"}
        assert shifted["risk_summary"]["route_id"] == shifted["route_id"]
        assert set(shifted["verdict"]) == {"status", "rank", "reason"}
        for cp in shifted["checkpoints"]:
            assert set(cp) == {"checkpoint_id", "arrival_time", "weather", "risk"}
            assert set(cp["weather"]) == {"status", "forecast_time", "wind_mph", "rain_inches_per_hour", "snow_inches_per_hour", "unavailable_reason"}
            assert set(cp["risk"]) == {"assessed", "level", "hazards", "governing_hazards", "explanation", "represented_from_miles", "represented_to_miles"}
    assert set(step["recommendation"]) == {"status", "recommended_route_id", "message", "deciding_factor", "caveats"}


def test_max_offset_hours_limits_the_number_of_steps(client, monkeypatch):
    install(monkeypatch)

    assert len(post(client, body(max_offset_hours=0)).json()["steps"]) == 1
    assert len(post(client, body(max_offset_hours=12)).json()["steps"]) == 13


def test_arrival_times_move_one_hour_per_step_and_the_route_itself_does_not_change(client, monkeypatch):
    install(monkeypatch)
    payload = body(max_offset_hours=3)

    steps = post(client, payload).json()["steps"]

    original = payload["routes"][0]
    for step in steps:
        shifted = step_route(step, "route-1")
        shift = timedelta(hours=step["offset_hours"])
        assert shifted["arrival_time"] == iso(datetime.fromisoformat(original["arrival_time"].replace("Z", "+00:00")) + shift)
        for sent, got in zip(original["checkpoints"], shifted["checkpoints"], strict=True):
            assert got["checkpoint_id"] == sent["checkpoint_id"]
            assert got["arrival_time"] == iso(datetime.fromisoformat(sent["arrival_time"].replace("Z", "+00:00")) + shift)
        assert shifted["risk_summary"]["duration_seconds"] == original["duration_seconds"]
        assert shifted["risk_summary"]["total_distance_miles"] == 100.0


def test_the_forecast_is_for_the_shifted_arrival_time(client, monkeypatch):
    install(monkeypatch)

    steps = post(client, body(max_offset_hours=6)).json()["steps"]

    for step in steps:
        for cp in step_route(step, "route-1")["checkpoints"]:
            arrival = datetime.fromisoformat(cp["arrival_time"].replace("Z", "+00:00"))
            forecast = datetime.fromisoformat(cp["weather"]["forecast_time"].replace("Z", "+00:00"))
            assert abs(forecast - arrival) <= timedelta(minutes=30)
    first_hit = step_route(steps[0], "route-1")["checkpoints"][0]["weather"]["forecast_time"]
    later_hit = step_route(steps[5], "route-1")["checkpoints"][0]["weather"]["forecast_time"]
    assert first_hit != later_hit


def test_all_forty_nine_shifts_cost_a_single_provider_request(client, monkeypatch):
    captured: list[httpx.Request] = []
    install(monkeypatch, open_meteo_by_route(captured))

    post(client, body())

    assert len(captured) == 1  # one hourly series per place covers every shift


def test_google_is_not_needed(client, monkeypatch):
    install(monkeypatch)

    response = post(client, body(max_offset_hours=1))

    assert response.status_code == 200  # no Google key is configured in the test settings


def test_the_real_service_is_built_without_a_google_key(settings):
    settings.GOOGLE_ROUTES_API_KEY = ""
    settings.GOOGLE_GEOCODING_API_KEY = ""

    service = build_forecast_timeline_service()

    assert isinstance(service, ForecastTimelineService)
    with pytest.raises(ServiceNotConfiguredError):  # the trip analysis, by contrast, does need the key
        build_trip_analysis_service()


# --- A shifted departure meets different weather --------------------------------------------------------------------------


def test_a_storm_over_the_fast_route_reaches_a_different_checkpoint_at_each_departure(client, monkeypatch):
    # Route 1 is stormy during the 22:00 forecast hour only. Its checkpoints are due at 16:30, 18:00, 19:30 and 21:00.
    #   shift 0: nearest hours 17:00, 18:00, 20:00, 21:00      -> no checkpoint meets the storm
    #   shift 1: ..., 22:00 (checkpoint 4 at 22:00)            -> checkpoint 4
    #   shift 2: ..., 22:00 (checkpoint 3 at 21:30: a tie, which goes to the later hour) -> checkpoint 3
    #   shift 3: 19:30, 21:00, 22:30 (nearest 23:00), 00:00    -> none
    storm = lambda hour_index: STORM_KMH if hour_index == 22 else CALM_KMH  # noqa: E731
    install(monkeypatch, open_meteo_by_route(wind={"route-1": storm}))

    steps = post(client, body(max_offset_hours=3)).json()["steps"]

    levels = [[cp["risk"]["level"]["key"] for cp in step_route(s, "route-1")["checkpoints"]] for s in steps]
    assert levels == [
        ["low", "low", "low", "low"],
        ["low", "low", "low", "no_travel"],
        ["low", "low", "no_travel", "low"],
        ["low", "low", "low", "low"],
    ]
    shift_one = step_route(steps[1], "route-1")["checkpoints"][-1]
    assert shift_one["arrival_time"] == "2026-12-08T22:00:00Z"
    assert shift_one["weather"]["forecast_time"] == "2026-12-08T22:00:00Z"
    assert shift_one["weather"]["wind_mph"] == pytest.approx(STORM_KMH / 1.609344, abs=0.001)
    shift_two = step_route(steps[2], "route-1")["checkpoints"][2]
    assert shift_two["arrival_time"] == "2026-12-08T21:30:00Z"
    assert shift_two["weather"]["forecast_time"] == "2026-12-08T22:00:00Z"  # the tie went to the later hour


def test_the_recommendation_follows_the_storm(client, monkeypatch):
    storm = lambda hour_index: STORM_KMH if hour_index == 22 else CALM_KMH  # noqa: E731
    install(monkeypatch, open_meteo_by_route(wind={"route-1": storm}))

    steps = post(client, body(max_offset_hours=3)).json()["steps"]

    assert [s["recommendation"]["recommended_route_id"] for s in steps] == ["route-1", "route-2", "route-2", "route-1"]
    hit = step_route(steps[1], "route-1")
    assert hit["verdict"]["status"] == "unsafe" and hit["verdict"]["rank"] is None
    assert hit["risk_summary"]["contains_no_travel"] is True
    assert step_route(steps[0], "route-1")["risk_summary"]["contains_no_travel"] is False
    assert "Route 1 is unavailable" in steps[1]["recommendation"]["message"]


def test_a_storm_over_every_route_gives_no_safe_route_for_that_shift(client, monkeypatch):
    storm = lambda hour_index: STORM_KMH if hour_index == 22 else CALM_KMH  # noqa: E731
    install(monkeypatch, open_meteo_by_route(wind={"route-1": storm, "route-2": storm}))

    steps = post(client, body(max_offset_hours=1)).json()["steps"]

    assert steps[1]["recommendation"]["status"] == "no_safe_route"
    assert steps[1]["recommendation"]["recommended_route_id"] is None
    assert steps[0]["recommendation"]["status"] == "recommended"


def test_a_heavier_load_changes_the_risk_at_every_shift(client, monkeypatch):
    install(monkeypatch, open_meteo_by_route(wind={"route-1": 64.4, "route-2": 64.4}))  # 40 mph

    light = post(client, body(load_weight_lb=30_000, max_offset_hours=1)).json()["steps"][1]
    heavy = post(client, body(load_weight_lb=45_000, max_offset_hours=1)).json()["steps"][1]

    assert {cp["risk"]["level"]["key"] for cp in step_route(light, "route-1")["checkpoints"]} == {"high"}
    heavy_checkpoints = step_route(heavy, "route-1")["checkpoints"]
    assert {cp["risk"]["level"]["key"] for cp in heavy_checkpoints} == {"severe"}
    assert heavy_checkpoints[0]["risk"]["hazards"][0]["load_rule"]["id"]


def test_shifts_past_the_end_of_the_forecast_are_unavailable_not_calm(client, monkeypatch):
    install(monkeypatch)
    # The 16 day forecast ends with the 23:00 hour on 23 December. Checkpoints are due 90 and 180 minutes after the
    # base time, so they arrive at 19:30 and 21:00 on 23 December before any shift.
    base = datetime(2026, 12, 23, 18, 0, tzinfo=UTC)
    payload = body(routes=[route(1, base=base, distances=(25.0, 50.0))], max_offset_hours=12)

    steps = post(client, payload).json()["steps"]

    def weather_at(shift, index):
        return step_route(steps[shift], "route-1")["checkpoints"][index]["weather"]

    assert weather_at(0, 0)["status"] == "available" and weather_at(0, 1)["status"] == "available"
    assert weather_at(2, 1)["status"] == "available"  # 23:00: the last forecast hour
    assert weather_at(4, 0)["status"] == "available"  # 23:30 is within 30 minutes of the last hour
    for shift, index in ((3, 1), (5, 0), (12, 0), (12, 1)):  # 00:00, 00:30, 07:30, 09:00: nothing to read
        weather = weather_at(shift, index)
        assert weather["status"] == "unavailable"
        assert weather["unavailable_reason"] == "beyond_forecast_horizon"
        assert weather["wind_mph"] is None and weather["forecast_time"] is None
    last = step_route(steps[12], "route-1")
    assert [cp["risk"]["assessed"] for cp in last["checkpoints"]] == [False, False]
    assert [cp["risk"]["level"] for cp in last["checkpoints"]] == [None, None]
    assert last["risk_summary"]["weather_complete"] is False and last["risk_summary"]["average_risk"] is None
    assert last["verdict"]["status"] == "not_assessed"
    assert steps[12]["recommendation"]["status"] == "weather_unavailable"
    assert steps[0]["recommendation"]["status"] == "recommended"


# --- Validation ---------------------------------------------------------------------------------------------------------


def errors(response):
    assert response.status_code == 400, response.content
    assert response.json()["error"]["code"] == "validation_error"
    return response.json()["error"]["details"]


def test_the_load_weight_is_required_and_never_defaulted(client):
    payload = body()
    del payload["load_weight_lb"]

    assert "load_weight_lb" in errors(post(client, payload))


@pytest.mark.parametrize("value", [-1, 200_001, "heavy"])
def test_the_load_weight_must_be_a_sensible_number(client, value):
    assert "load_weight_lb" in errors(post(client, body(load_weight_lb=value)))


@pytest.mark.parametrize("value", [-1, 49, 1.5, "all"])
def test_max_offset_hours_must_be_a_whole_number_from_zero_to_48(client, value):
    assert "max_offset_hours" in errors(post(client, body(max_offset_hours=value)))


def test_routes_are_required(client):
    assert "routes" in errors(post(client, body(routes=[])))


def test_a_route_needs_checkpoints(client):
    bad = route(1)
    bad["checkpoints"] = []

    assert "routes" in errors(post(client, body(routes=[bad])))


def test_route_ids_must_be_unique(client):
    assert "routes" in errors(post(client, body(routes=[route(1), route(1)])))


def test_checkpoint_ids_must_be_unique_across_routes(client):
    second = route(2)
    second["checkpoints"][0]["checkpoint_id"] = "route-1-cp-1"

    assert "routes" in errors(post(client, body(routes=[route(1), second])))


def test_distances_must_increase_along_the_route(client):
    bad = route(1, distances=(25.0, 25.0, 75.0))

    assert "distance_from_origin_miles" in json.dumps(errors(post(client, body(routes=[bad]))))


def test_arrival_times_must_not_go_backwards(client):
    bad = route(1)
    bad["checkpoints"][2]["arrival_time"] = bad["checkpoints"][0]["arrival_time"]

    assert "arrival_time" in json.dumps(errors(post(client, body(routes=[bad]))))


@pytest.mark.parametrize("field,value", [("latitude", 91), ("longitude", -181), ("distance_from_origin_miles", -5)])
def test_checkpoint_numbers_are_range_checked(client, field, value):
    bad = route(1)
    bad["checkpoints"][0][field] = value

    assert errors(post(client, body(routes=[bad])))


def test_too_many_checkpoints_asks_for_a_longer_interval(client):
    many = route(1, distances=tuple(float(d) for d in range(1, 302)))

    details = errors(post(client, body(routes=[many])))

    assert "300" in json.dumps(details)


def test_too_many_checkpoints_across_routes_is_refused_too(client):
    half = tuple(float(d) for d in range(1, 151))
    first, second = route(1, distances=half), route(2, distances=half)
    second["checkpoints"] = [{**c, "checkpoint_id": f"b-{c['checkpoint_id']}"} for c in second["checkpoints"]]
    first["checkpoints"] += [{**second["checkpoints"][0], "checkpoint_id": "extra", "distance_from_origin_miles": 151.0, "arrival_time": first["checkpoints"][-1]["arrival_time"]}]

    assert "routes" in errors(post(client, body(routes=[first, second])))


def test_exactly_the_checkpoint_limit_is_accepted(client, monkeypatch):
    install(monkeypatch)
    distances = tuple(float(d) for d in range(1, 301))

    response = post(client, body(routes=[route(1, distances=distances)], max_offset_hours=0))

    assert response.status_code == 200


def test_get_is_not_allowed(client):
    assert client.get(URL).status_code == 405


# --- Provider failures --------------------------------------------------------------------------------------------------


def test_a_provider_timeout_is_a_504(client, monkeypatch):
    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    install(monkeypatch, slow)

    response = post(client, body())

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "upstream_timeout"


def test_a_provider_rate_limit_is_a_503(client, monkeypatch):
    install(monkeypatch, lambda request: httpx.Response(429, json={"error": True, "reason": "Too many requests"}))

    response = post(client, body())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "upstream_rate_limited"


# --- Transfer -----------------------------------------------------------------------------------------------------------


def test_the_response_is_compressed_for_clients_that_accept_it(client, monkeypatch):
    install(monkeypatch)
    plain = post(client, body())

    packed = post(client, body(), HTTP_ACCEPT_ENCODING="gzip")

    assert packed["Content-Encoding"] == "gzip"
    assert len(packed.content) < len(plain.content) / 5
    assert json.loads(gzip.decompress(packed.content)) == plain.json()
