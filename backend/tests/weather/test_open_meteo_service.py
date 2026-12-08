import copy
import json
import logging
from pathlib import Path

import httpx
import pytest

from apps.core.exceptions import ExternalServiceError, UpstreamRateLimitError, UpstreamTimeoutError
from apps.core.geo import Coordinates
from apps.weather.services.open_meteo_service import (
    FORECAST_URL,
    HOURLY_VARIABLES,
    MAX_LOCATIONS_PER_REQUEST,
    OpenMeteoService,
)
from tests.helpers import open_meteo_item

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "open_meteo_live_2_locations.json"
START = 1_800_000_000
CHICAGO, DENVER = Coordinates(41.8781, -87.6298), Coordinates(39.7392, -104.9903)


def make_service(handler) -> OpenMeteoService:
    return OpenMeteoService(timeout_seconds=5, client=httpx.Client(transport=httpx.MockTransport(handler)))


def respond_with(payload, status=200):
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(status, json=payload)

    return handler, captured


def echo_handler(captured):
    """Answers like Open-Meteo: one result per requested latitude, wind speed = that latitude."""

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        latitudes = [float(v) for v in request.url.params["latitude"].split(",")]
        items = [open_meteo_item(START, 24, wind=lat) for lat in latitudes]
        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    return handler


# --- Real captured response ---------------------------------------------------------------------


def test_parses_a_real_captured_open_meteo_response():
    raw = json.loads(FIXTURE.read_text())  # captured live from api.open-meteo.com, not synthetic
    handler, _ = respond_with(raw)

    chicago, denver = make_service(handler).fetch_hourly([CHICAGO, DENVER], 2)

    assert len(chicago.times) == len(denver.times) == 48
    assert chicago.times == tuple(raw[0]["hourly"]["time"])
    assert denver.wind_kmh == tuple(raw[1]["hourly"]["wind_speed_10m"])
    assert chicago.snowfall_cm == tuple(raw[0]["hourly"]["snowfall"])
    assert all(b - a == 3600 for a, b in zip(chicago.times, chicago.times[1:]))


# --- Request ---------------------------------------------------------------------------------------


def test_request_asks_for_explicit_units_epoch_times_gmt_and_the_right_window():
    handler, captured = respond_with(json.loads(FIXTURE.read_text()))

    make_service(handler).fetch_hourly([CHICAGO, DENVER], 2)

    request = captured[0]
    params = request.url.params
    assert str(request.url).startswith(FORECAST_URL)
    assert params["latitude"] == "41.8781,39.7392"
    assert params["longitude"] == "-87.6298,-104.9903"
    assert params["hourly"] == ",".join(HOURLY_VARIABLES) == "wind_speed_10m,rain,showers,snowfall"
    assert params["wind_speed_unit"] == "kmh"
    assert params["precipitation_unit"] == "mm"
    assert params["timeformat"] == "unixtime"
    assert params["timezone"] == "GMT"
    assert params["forecast_days"] == "2"


def test_a_single_location_response_is_an_object_not_a_list():
    handler, _ = respond_with(open_meteo_item(START, 24, wind=12.5))

    (series,) = make_service(handler).fetch_hourly([CHICAGO], 1)

    assert series.wind_kmh[0] == 12.5


def test_locations_are_batched_and_order_is_preserved():
    captured: list[httpx.Request] = []
    locations = [Coordinates(10 + i * 0.1, -90.0) for i in range(120)]

    series = make_service(echo_handler(captured)).fetch_hourly(locations, 1)

    assert [len(r.url.params["latitude"].split(",")) for r in captured] == [50, 50, 20]
    assert MAX_LOCATIONS_PER_REQUEST == 50
    assert [s.wind_kmh[0] for s in series] == pytest.approx([loc.latitude for loc in locations], abs=1e-4)


def test_no_locations_makes_no_request():
    captured: list[httpx.Request] = []

    assert make_service(echo_handler(captured)).fetch_hourly([], 1) == []
    assert captured == []


@pytest.mark.parametrize("days", [0, -1, 17])
def test_forecast_days_outside_the_documented_range_is_rejected(days):
    with pytest.raises(ValueError):
        make_service(echo_handler([])).fetch_hourly([CHICAGO], days)


# --- Data quality --------------------------------------------------------------------------------


def test_missing_values_stay_missing_and_are_never_turned_into_zero():
    item = open_meteo_item(START, 3, snow=lambda i: None if i == 1 else 0.2)
    handler, _ = respond_with(item)

    (series,) = make_service(handler).fetch_hourly([CHICAGO], 1)

    assert series.snowfall_cm == (0.2, None, 0.2)


def test_non_finite_values_are_treated_as_missing():
    item = open_meteo_item(START, 2)
    text = json.dumps(item).replace('"snowfall": [0.0, 0.0]', '"snowfall": [NaN, 0.0]')
    assert "NaN" in text
    def handler(request):
        return httpx.Response(200, content=text.encode(), headers={"Content-Type": "application/json"})

    (series,) = make_service(handler).fetch_hourly([CHICAGO], 1)

    assert series.snowfall_cm == (None, 0.0)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda item: item["hourly_units"].update(wind_speed_10m="mph"),
        lambda item: item["hourly_units"].update(snowfall="inch"),
        lambda item: item["hourly_units"].update(rain="inch"),
        lambda item: item["hourly_units"].pop("showers"),
        lambda item: item["hourly"].pop("rain"),
        lambda item: item["hourly"]["snowfall"].pop(),
        lambda item: item["hourly"]["wind_speed_10m"].__setitem__(0, "windy"),
        lambda item: item.pop("hourly"),
    ],
    ids=["wind-unit", "snow-unit", "rain-unit", "no-unit", "no-column", "short-array", "non-numeric", "no-hourly"],
)
def test_unexpected_units_or_shapes_are_rejected_not_converted_wrongly(mutate):
    item = open_meteo_item(START, 24)
    mutate(item)
    handler, _ = respond_with(item)

    with pytest.raises(ExternalServiceError):
        make_service(handler).fetch_hourly([CHICAGO], 1)


def test_a_result_count_that_does_not_match_the_request_is_rejected():
    handler, _ = respond_with([open_meteo_item(START, 24), open_meteo_item(START, 24)])

    with pytest.raises(ExternalServiceError):
        make_service(handler).fetch_hourly([CHICAGO, DENVER, Coordinates(30, -90)], 1)


def test_non_json_body_is_rejected():
    def handler(request):
        return httpx.Response(200, content=b"<html>maintenance</html>")

    with pytest.raises(ExternalServiceError):
        make_service(handler).fetch_hourly([CHICAGO], 1)


# --- Failure handling --------------------------------------------------------------------------------


def test_http_429_is_a_rate_limit_error():
    handler, _ = respond_with({"error": True, "reason": "Too many requests"}, status=429)

    with pytest.raises(UpstreamRateLimitError):
        make_service(handler).fetch_hourly([CHICAGO], 1)


@pytest.mark.parametrize("reason", ["Minutely API request limit exceeded.", "Daily API request limit exceeded."])
def test_a_400_that_reports_an_exhausted_limit_is_a_rate_limit_error(reason):
    handler, _ = respond_with({"error": True, "reason": reason}, status=400)

    with pytest.raises(UpstreamRateLimitError) as caught:
        make_service(handler).fetch_hourly([CHICAGO], 1)

    assert caught.value.status_code == 503


def test_other_400_errors_are_provider_errors_and_the_reason_is_only_logged(caplog):
    reason = "Cannot initialize WeatherVariable from invalid String value"
    handler, _ = respond_with({"error": True, "reason": reason}, status=400)

    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        make_service(handler).fetch_hourly([CHICAGO], 1)

    assert not isinstance(caught.value, UpstreamRateLimitError)
    assert reason not in caught.value.message
    assert reason in caplog.text


def test_server_errors_and_timeouts_map_to_502_and_504():
    handler, _ = respond_with({}, status=503)
    with pytest.raises(ExternalServiceError) as caught:
        make_service(handler).fetch_hourly([CHICAGO], 1)
    assert caught.value.status_code == 502

    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(UpstreamTimeoutError) as timeout:
        make_service(slow).fetch_hourly([CHICAGO], 1)
    assert timeout.value.status_code == 504


def test_fixture_is_not_mutated_between_tests():
    # Guards the shared fixture file: it must stay a 2-location, 48-hour real capture.
    raw = json.loads(FIXTURE.read_text())
    assert len(raw) == 2 and len(raw[0]["hourly"]["time"]) == 48
    assert copy.deepcopy(raw) == raw
