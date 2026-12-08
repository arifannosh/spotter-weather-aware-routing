import json
import uuid
from datetime import UTC, datetime, timedelta
from io import StringIO

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.weather.dependencies import build_weather_service
from apps.weather.serializers import MAX_CHECKPOINTS_PER_REQUEST
from apps.weather.services.open_meteo_service import OpenMeteoService
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.services.weather_checkpoint_service import WeatherCheckpointService
from tests.helpers import open_meteo_item

URL = "/api/weather/checkpoints/"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TODAY_EPOCH = int(datetime(2026, 12, 8, tzinfo=UTC).timestamp())
CHICAGO = (41.8781, -87.6298)
DENVER = (39.7392, -104.9903)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    """The service reads 'now' from Django's clock; freeze it so forecast windows are deterministic."""
    monkeypatch.setattr("apps.weather.services.weather_checkpoint_service.timezone.now", lambda: NOW)
    monkeypatch.setattr("apps.weather.management.commands.check_weather_integration.timezone.now", lambda: NOW)


def open_meteo_answering(captured, *, wind=100.0, snow=0.0):
    """Answers like Open-Meteo: one hourly series per requested location, from 00:00 UTC today."""

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        days = int(request.url.params["forecast_days"])
        places = len(request.url.params["latitude"].split(","))
        items = [open_meteo_item(TODAY_EPOCH, days * 24, wind=wind, snow=snow) for _ in range(places)]
        return httpx.Response(200, json=items if places > 1 else items[0])

    return handler


def install_service(monkeypatch, handler):
    """Real view + serializers + services; only the network is replaced by httpx.MockTransport."""
    client = httpx.Client(transport=httpx.MockTransport(handler))
    service = WeatherCheckpointService(
        OpenMeteoService(timeout_seconds=5, client=client),
        WeatherCacheService(ttl_seconds=60, cache=LocMemCache(f"api-{uuid.uuid4()}", {})),
    )
    monkeypatch.setattr("apps.weather.views.build_weather_service", lambda: service)
    monkeypatch.setattr("apps.weather.management.commands.check_weather_integration.build_weather_service", lambda: service)
    return service


def checkpoint(checkpoint_id, place=CHICAGO, arrival="2026-12-08T14:10:00Z"):
    return {"checkpoint_id": checkpoint_id, "latitude": place[0], "longitude": place[1], "arrival_time": arrival}


def post(client, payload):
    return client.post(URL, data=json.dumps(payload), content_type="application/json")


# --- Success contract ---------------------------------------------------------------------------


def test_returns_weather_for_each_checkpoint_in_the_documented_shape(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([], wind=100.0, snow=2.54))

    response = post(client, {"checkpoints": [checkpoint("route-1-cp-1"), checkpoint("route-1-cp-2", DENVER, "2026-12-08T16:40:00Z")]})

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"source", "available_count", "unavailable_count", "checkpoints"}
    assert (data["available_count"], data["unavailable_count"]) == (2, 0)
    first, second = data["checkpoints"]
    assert first == {
        "checkpoint_id": "route-1-cp-1",
        "arrival_time": "2026-12-08T14:10:00Z",
        "status": "available",
        "forecast_time": "2026-12-08T14:00:00Z",
        "wind_mph": pytest.approx(62.137, abs=0.001),
        "rain_inches_per_hour": 0.0,
        "snow_inches_per_hour": pytest.approx(1.0, abs=0.001),
        "unavailable_reason": None,
    }
    assert second["checkpoint_id"] == "route-1-cp-2" and second["forecast_time"] == "2026-12-08T17:00:00Z"


def test_the_forecast_hour_follows_the_arrival_time_not_the_request_time(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))

    data = post(client, {"checkpoints": [checkpoint("late", arrival="2026-12-08T21:20:00Z")]}).json()

    assert data["checkpoints"][0]["forecast_time"] == "2026-12-08T21:00:00Z"  # frozen 'now' is 12:00


def test_an_arrival_with_a_utc_offset_is_compared_as_the_same_instant(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))

    result = post(client, {"checkpoints": [checkpoint("a", arrival="2026-12-08T08:10:00-08:00")]}).json()["checkpoints"][0]

    assert result["arrival_time"] == "2026-12-08T16:10:00Z"
    assert result["forecast_time"] == "2026-12-08T16:00:00Z"


def test_an_arrival_without_an_offset_is_read_as_utc(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))

    result = post(client, {"checkpoints": [checkpoint("a", arrival="2026-12-08T13:10:00")]}).json()["checkpoints"][0]

    assert result["arrival_time"] == "2026-12-08T13:10:00Z"
    assert result["forecast_time"] == "2026-12-08T13:00:00Z"


def test_the_open_meteo_attribution_is_part_of_every_response(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))

    source = post(client, {"checkpoints": [checkpoint("a")]}).json()["source"]

    assert source == {"name": "Open-Meteo", "url": "https://open-meteo.com/", "license": "CC BY 4.0"}


def test_many_checkpoints_are_sent_to_the_provider_in_one_batched_call(client, monkeypatch):
    captured: list[httpx.Request] = []
    install_service(monkeypatch, open_meteo_answering(captured))
    checkpoints = [checkpoint(f"cp-{i}", CHICAGO if i % 2 else DENVER, f"2026-12-08T{13 + i % 8:02d}:00:00Z") for i in range(40)]

    response = post(client, {"checkpoints": checkpoints})

    assert response.status_code == 200 and len(response.json()["checkpoints"]) == 40
    assert len(captured) == 1
    assert len(captured[0].url.params["latitude"].split(",")) == 2  # two distinct places, not 40


def test_a_repeated_request_is_answered_from_the_cache(client, monkeypatch):
    captured: list[httpx.Request] = []
    install_service(monkeypatch, open_meteo_answering(captured))
    payload = {"checkpoints": [checkpoint("a"), checkpoint("b", DENVER)]}

    first = post(client, payload).json()
    second = post(client, payload).json()

    assert len(captured) == 1
    assert first == second


# --- Unavailable forecast ----------------------------------------------------------------------------------------


def test_an_arrival_beyond_the_forecast_horizon_is_unavailable_with_null_values(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))
    payload = {"checkpoints": [checkpoint("soon"), checkpoint("far", arrival=(NOW + timedelta(days=21)).isoformat())]}

    response = post(client, payload)

    assert response.status_code == 200
    data = response.json()
    assert (data["available_count"], data["unavailable_count"]) == (1, 1)
    far = data["checkpoints"][1]
    assert far["status"] == "unavailable"
    assert far["unavailable_reason"] == "beyond_forecast_horizon"
    assert far["forecast_time"] is None
    assert far["wind_mph"] is None and far["rain_inches_per_hour"] is None and far["snow_inches_per_hour"] is None


def test_a_missing_hourly_value_is_reported_unavailable_not_zero(client, monkeypatch):
    def handler(request):
        item = open_meteo_item(TODAY_EPOCH, 24, wind=lambda i: None if i == 14 else 20.0)
        return httpx.Response(200, json=item)

    install_service(monkeypatch, handler)

    result = post(client, {"checkpoints": [checkpoint("a", arrival="2026-12-08T14:05:00Z")]}).json()["checkpoints"][0]

    assert result["status"] == "unavailable" and result["unavailable_reason"] == "missing_data"
    assert result["wind_mph"] is None


# --- Validation ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"checkpoints": []},
        {"checkpoints": "nope"},
        {"checkpoints": [{"latitude": 1, "longitude": 2, "arrival_time": "2026-12-08T14:00:00Z"}]},
        {"checkpoints": [checkpoint("a") | {"latitude": 91}]},
        {"checkpoints": [checkpoint("a") | {"latitude": -90.5}]},
        {"checkpoints": [checkpoint("a") | {"longitude": 180.5}]},
        {"checkpoints": [checkpoint("a") | {"longitude": "west"}]},
        {"checkpoints": [checkpoint("a") | {"arrival_time": "tomorrow"}]},
        {"checkpoints": [checkpoint("a") | {"checkpoint_id": ""}]},
        {"checkpoints": [checkpoint("a") | {"checkpoint_id": "x" * 101}]},
    ],
    ids=[
        "empty-body",
        "empty-list",
        "not-a-list",
        "missing-id",
        "lat-over-90",
        "lat-under-minus-90",
        "lng-over-180",
        "lng-not-a-number",
        "bad-datetime",
        "blank-id",
        "id-too-long",
    ],
)
def test_invalid_input_returns_400_before_any_provider_call(client, monkeypatch, payload):
    captured: list[httpx.Request] = []
    install_service(monkeypatch, open_meteo_answering(captured))

    response = post(client, payload)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "checkpoints" in error["details"]
    assert captured == []


def test_duplicate_checkpoint_ids_are_rejected_naming_the_id(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))

    response = post(client, {"checkpoints": [checkpoint("dup"), checkpoint("ok", DENVER), checkpoint("dup")]})

    assert response.status_code == 400
    assert "dup" in json.dumps(response.json()["error"]["details"])
    assert "ok" not in json.dumps(response.json()["error"]["details"]).replace("checkpoint_id", "")


def test_more_than_the_maximum_number_of_checkpoints_is_rejected(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))
    checkpoints = [checkpoint(f"cp-{i}") for i in range(MAX_CHECKPOINTS_PER_REQUEST + 1)]

    response = post(client, {"checkpoints": checkpoints})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


def test_exactly_the_maximum_number_of_checkpoints_is_accepted(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))
    checkpoints = [checkpoint(f"cp-{i}") for i in range(MAX_CHECKPOINTS_PER_REQUEST)]

    assert post(client, {"checkpoints": checkpoints}).status_code == 200


def test_non_finite_numbers_are_rejected(client, monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))
    raw = '{"checkpoints": [{"checkpoint_id": "a", "latitude": NaN, "longitude": 1, "arrival_time": "2026-12-08T14:00:00Z"}]}'

    response = client.post(URL, data=raw, content_type="application/json")

    assert response.status_code == 400


def test_non_json_bodies_are_rejected(client):
    response = client.post(URL, data="checkpoints=1", content_type="application/x-www-form-urlencoded")

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"


def test_get_is_not_allowed(client):
    assert client.get(URL).status_code == 405


# --- Provider failures ----------------------------------------------------------------------------------------------


def test_provider_timeout_is_a_504(client, monkeypatch):
    def slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    install_service(monkeypatch, slow)

    response = post(client, {"checkpoints": [checkpoint("a")]})

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "upstream_timeout"


@pytest.mark.parametrize(
    "status,payload",
    [(429, {"error": True, "reason": "Too many requests"}), (400, {"error": True, "reason": "Daily API request limit exceeded."})],
    ids=["http-429", "limit-in-400"],
)
def test_provider_rate_limit_is_a_503(client, monkeypatch, status, payload):
    install_service(monkeypatch, lambda request: httpx.Response(status, json=payload))

    response = post(client, {"checkpoints": [checkpoint("a")]})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "upstream_rate_limited"


def test_provider_failure_is_a_502_that_does_not_leak_provider_text(client, monkeypatch):
    install_service(monkeypatch, lambda request: httpx.Response(500, json={"error": True, "reason": "internal secret detail"}))

    response = post(client, {"checkpoints": [checkpoint("a")]})

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "external_service_error"
    assert "internal secret detail" not in response.content.decode()


def test_an_unreadable_provider_answer_is_a_502_and_never_a_guess(client, monkeypatch):
    install_service(monkeypatch, lambda request: httpx.Response(200, json={"unexpected": "shape"}))

    response = post(client, {"checkpoints": [checkpoint("a")]})

    assert response.status_code == 502
    assert "checkpoints" not in response.json()


# --- Wiring and the live-check command -------------------------------------------------------------------------------


def test_the_production_service_is_built_from_settings_without_network_access():
    assert isinstance(build_weather_service(), WeatherCheckpointService)


def test_smoke_command_summarises_a_successful_run(monkeypatch):
    install_service(monkeypatch, open_meteo_answering([]))
    out = StringIO()

    call_command("check_weather_integration", stdout=out)

    text = out.getvalue()
    assert "Chicago+3h" in text and "Denver+100h" in text
    assert "UNAVAILABLE: beyond_forecast_horizon" in text  # the +20 days probe is never guessed
    assert "parsed successfully" in text


def test_smoke_command_fails_clearly_when_the_provider_errors(monkeypatch):
    install_service(monkeypatch, lambda request: httpx.Response(500, json={}))

    with pytest.raises(CommandError, match="external_service_error"):
        call_command("check_weather_integration")
