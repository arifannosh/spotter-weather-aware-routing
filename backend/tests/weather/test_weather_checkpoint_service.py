import uuid
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from django.core.cache.backends.locmem import LocMemCache

from apps.core.exceptions import UpstreamRateLimitError, UpstreamTimeoutError
from apps.core.geo import Coordinates
from apps.weather.domain import CheckpointForecastRequest, UnavailableReason, WeatherStatus
from apps.weather.services.weather_cache_service import WeatherCacheService
from apps.weather.services.weather_checkpoint_service import WeatherCheckpointService
from apps.weather.units import cm_to_inches, kmh_to_mph, mm_to_inches
from tests.helpers import hourly_series

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TODAY = datetime(2026, 12, 8, tzinfo=UTC)  # the provider's window starts at 00:00 UTC today
CHICAGO = Coordinates(41.8781, -87.6298)
DENVER = Coordinates(39.7392, -104.9903)


def wind_for_hour(index: int) -> float:
    """Default fake wind: the hour index is encoded in the value so tests can tell which hour was used."""
    return 10.0 + index


class FakeProvider:
    """Stands in for Open-Meteo: records every call and answers with an hourly series from 00:00 UTC."""

    def __init__(self, *, start: datetime = TODAY, wind=wind_for_hour, rain=0.0, showers=0.0, snow=0.0, error=None):
        self.start = start
        self.series_args = {"wind": wind, "rain": rain, "showers": showers, "snow": snow}
        self.error = error
        self.calls: list[tuple[list[Coordinates], int]] = []

    def fetch_hourly(self, locations, forecast_days):
        self.calls.append((list(locations), forecast_days))
        if self.error is not None:
            raise self.error
        return [hourly_series(int(self.start.timestamp()), forecast_days * 24, **self.series_args) for _ in locations]


def make_service(provider: FakeProvider) -> WeatherCheckpointService:
    cache = WeatherCacheService(ttl_seconds=60, cache=LocMemCache(f"svc-{uuid.uuid4()}", {}))
    return WeatherCheckpointService(provider, cache)


def req(checkpoint_id: str, arrival: datetime, coordinates: Coordinates = CHICAGO) -> CheckpointForecastRequest:
    return CheckpointForecastRequest(checkpoint_id=checkpoint_id, coordinates=coordinates, arrival_time=arrival)


def at(hour: int, minute: int = 0, *, day: int = 8) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


# --- Selection is based on the truck's ETA, never on "now" ------------------------------------------


def test_each_checkpoint_gets_the_forecast_hour_closest_to_its_own_arrival():
    service = make_service(FakeProvider())

    near, far = service.get_weather([req("near", at(13, 10)), req("far", at(16, 40))], now=NOW)

    assert near.forecast_time == at(13) and far.forecast_time == at(17)
    assert near.wind_mph == kmh_to_mph(wind_for_hour(13))
    assert far.wind_mph == kmh_to_mph(wind_for_hour(17))


def test_the_submission_time_hour_is_not_used_for_a_later_arrival():
    current_hour_wind = kmh_to_mph(wind_for_hour(12))  # what "current weather" would have returned

    (result,) = make_service(FakeProvider()).get_weather([req("c", at(20, 5))], now=NOW)

    assert result.wind_mph != current_hour_wind
    assert result.forecast_time == at(20)


def test_default_now_comes_from_the_clock(monkeypatch):
    monkeypatch.setattr("apps.weather.services.weather_checkpoint_service.timezone.now", lambda: NOW)
    provider = FakeProvider()

    make_service(provider).get_weather([req("c", at(13))])

    assert provider.calls[0][1] == 1


def test_an_arrival_exactly_halfway_between_hours_uses_the_later_hour():
    (result,) = make_service(FakeProvider()).get_weather([req("c", at(13, 30))], now=NOW)

    assert result.forecast_time == at(14)


def test_arrival_times_in_other_zones_are_compared_as_instants():
    local = datetime(2026, 12, 8, 8, 10, tzinfo=timezone(timedelta(hours=-8)))  # 16:10 UTC
    ist = datetime(2026, 12, 8, 21, 40, tzinfo=timezone(timedelta(hours=5, minutes=30)))  # 16:10 UTC
    service = make_service(FakeProvider())

    a, b = service.get_weather([req("a", local), req("b", ist)], now=NOW)

    assert a.forecast_time == b.forecast_time == at(16)
    assert a.arrival_time == local and b.arrival_time == ist  # echoed exactly as received


def test_ambiguous_local_times_at_the_end_of_daylight_saving_resolve_to_different_hours():
    chicago = ZoneInfo("America/Chicago")
    first_pass = datetime(2026, 11, 1, 1, 30, tzinfo=chicago, fold=0)  # 01:30 CDT = 06:30 UTC
    second_pass = datetime(2026, 11, 1, 1, 30, tzinfo=chicago, fold=1)  # 01:30 CST = 07:30 UTC
    now = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    service = make_service(FakeProvider(start=now))

    a, b = service.get_weather([req("a", first_pass), req("b", second_pass)], now=now)

    assert a.forecast_time == datetime(2026, 11, 1, 7, tzinfo=UTC)
    assert b.forecast_time == datetime(2026, 11, 1, 8, tzinfo=UTC)


def test_values_are_converted_to_the_units_the_api_promises():
    provider = FakeProvider(wind=100.0, rain=2.0, showers=1.2, snow=3.71)

    (result,) = make_service(provider).get_weather([req("c", at(14))], now=NOW)

    assert result.status == WeatherStatus.AVAILABLE
    assert result.wind_mph == pytest.approx(62.137, abs=0.001)
    assert result.rain_inches_per_hour == mm_to_inches(3.2) == pytest.approx(0.126, abs=0.001)  # rain + showers
    assert result.snow_inches_per_hour == cm_to_inches(3.71) == pytest.approx(1.461, abs=0.001)


def test_snow_is_not_added_to_rain():
    (result,) = make_service(FakeProvider(snow=5.0)).get_weather([req("c", at(14))], now=NOW)

    assert result.rain_inches_per_hour == 0.0
    assert result.snow_inches_per_hour > 1.9


# --- Results line up with the request ---------------------------------------------------------------


def test_results_keep_request_order_and_ids_across_locations():
    service = make_service(FakeProvider())
    requests = [req("z", at(15), DENVER), req("a", at(13), CHICAGO), req("m", at(14), DENVER)]

    results = service.get_weather(requests, now=NOW)

    assert [r.checkpoint_id for r in results] == ["z", "a", "m"]
    assert [r.forecast_time.hour for r in results] == [15, 13, 14]


def test_no_requests_means_no_provider_call():
    provider = FakeProvider()

    assert make_service(provider).get_weather([], now=NOW) == []
    assert provider.calls == []


# --- Missing or unusable data is never papered over --------------------------------------------------


def test_a_missing_value_makes_that_checkpoint_unavailable_without_borrowing_a_neighbour():
    provider = FakeProvider(wind=lambda i: None if i == 14 else wind_for_hour(i))
    service = make_service(provider)

    before, gap, after = service.get_weather([req("b", at(13)), req("g", at(14)), req("a", at(15))], now=NOW)

    assert (before.status, after.status) == (WeatherStatus.AVAILABLE, WeatherStatus.AVAILABLE)
    assert gap.status == WeatherStatus.UNAVAILABLE
    assert gap.unavailable_reason == UnavailableReason.MISSING_DATA
    assert gap.wind_mph is None and gap.rain_inches_per_hour is None and gap.snow_inches_per_hour is None
    assert gap.forecast_time is None


@pytest.mark.parametrize("column", ["rain", "showers", "snow"])
def test_any_missing_column_makes_the_hour_unavailable(column):
    provider = FakeProvider(**{column: lambda i: None if i == 14 else 0.0})

    (result,) = make_service(provider).get_weather([req("c", at(14))], now=NOW)

    assert result.status == WeatherStatus.UNAVAILABLE
    assert result.unavailable_reason == UnavailableReason.MISSING_DATA


def test_a_negative_value_is_treated_as_invalid_data():
    provider = FakeProvider(rain=lambda i: -0.5 if i == 14 else 0.0)

    (result,) = make_service(provider).get_weather([req("c", at(14))], now=NOW)

    assert result.status == WeatherStatus.UNAVAILABLE
    assert result.unavailable_reason == UnavailableReason.MISSING_DATA


def test_an_arrival_beyond_the_forecast_reach_is_unavailable_not_clamped():
    far = NOW + timedelta(days=20)
    provider = FakeProvider()

    near, beyond = make_service(provider).get_weather([req("near", at(13)), req("far", far)], now=NOW)

    assert provider.calls[0][1] == 16  # asked for the provider's maximum, no more
    assert near.status == WeatherStatus.AVAILABLE
    assert beyond.status == WeatherStatus.UNAVAILABLE
    assert beyond.unavailable_reason == UnavailableReason.BEYOND_FORECAST_HORIZON
    assert beyond.wind_mph is None


def test_an_arrival_before_the_forecast_window_is_unavailable():
    (result,) = make_service(FakeProvider()).get_weather([req("c", at(10, day=7))], now=NOW)

    assert result.status == WeatherStatus.UNAVAILABLE
    assert result.unavailable_reason == UnavailableReason.BEFORE_FORECAST_WINDOW


# --- How many days are requested ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "arrival,days",
    [
        (at(12), 1),  # today
        (at(22, 59), 1),  # still today, even with the +1 h margin
        (at(23, 40), 2),  # the margin crosses midnight, so the next day is needed for the nearest hour
        (at(10, day=9), 2),
        (at(10, day=10), 3),
        (NOW + timedelta(days=30), 16),  # clamped to the provider maximum
    ],
)
def test_forecast_days_cover_the_latest_arrival(arrival, days):
    provider = FakeProvider()

    make_service(provider).get_weather([req("c", arrival)], now=NOW)

    assert provider.calls[0][1] == days


def test_the_window_is_sized_by_the_latest_arrival_across_all_checkpoints():
    provider = FakeProvider()

    make_service(provider).get_weather([req("early", at(13)), req("late", at(9, day=10))], now=NOW)

    assert len(provider.calls) == 1
    assert provider.calls[0][1] == 3


# --- Batching and caching -------------------------------------------------------------------------------


def test_checkpoints_at_the_same_place_cost_a_single_forecast_lookup():
    provider = FakeProvider()
    requests = [req(f"c{i}", at(13 + i)) for i in range(4)]

    results = make_service(provider).get_weather(requests, now=NOW)

    assert [len(locations) for locations, _ in provider.calls] == [1]
    assert [r.forecast_time.hour for r in results] == [13, 14, 15, 16]


def test_points_in_the_same_kilometre_cell_share_a_lookup_and_are_sent_as_the_cell_centre():
    provider = FakeProvider()
    close = Coordinates(41.8801, -87.6321)

    make_service(provider).get_weather([req("a", at(13), CHICAGO), req("b", at(14), close)], now=NOW)

    assert provider.calls[0][0] == [Coordinates(41.88, -87.63)]


def test_distinct_places_are_fetched_together_in_one_call():
    provider = FakeProvider()

    make_service(provider).get_weather([req("a", at(13), CHICAGO), req("b", at(14), DENVER)], now=NOW)

    assert len(provider.calls) == 1
    assert len(provider.calls[0][0]) == 2


def test_a_repeat_request_is_served_from_the_cache():
    provider = FakeProvider()
    service = make_service(provider)
    requests = [req("a", at(13)), req("b", at(16, 40), DENVER)]

    first = service.get_weather(requests, now=NOW)
    second = service.get_weather(requests, now=NOW)

    assert len(provider.calls) == 1
    assert first == second


def test_only_the_places_missing_from_the_cache_are_fetched():
    provider = FakeProvider()
    service = make_service(provider)
    service.get_weather([req("a", at(13), CHICAGO)], now=NOW)

    service.get_weather([req("a", at(13), CHICAGO), req("b", at(13), DENVER)], now=NOW)

    assert [len(locations) for locations, _ in provider.calls] == [1, 1]
    assert provider.calls[1][0] == [WeatherCacheService.grid_point(DENVER)]


def test_a_cached_forecast_that_is_too_short_for_a_later_arrival_is_refetched():
    provider = FakeProvider()
    service = make_service(provider)
    service.get_weather([req("today", at(13))], now=NOW)

    service.get_weather([req("later", at(12, day=10))], now=NOW)

    assert [days for _, days in provider.calls] == [1, 3]


def test_a_longer_cached_forecast_serves_a_shorter_trip():
    provider = FakeProvider()
    service = make_service(provider)
    service.get_weather([req("long", at(12, day=10))], now=NOW)

    (result,) = service.get_weather([req("short", at(13))], now=NOW)

    assert len(provider.calls) == 1
    assert result.status == WeatherStatus.AVAILABLE


# --- Provider failures --------------------------------------------------------------------------------------


@pytest.mark.parametrize("error", [UpstreamTimeoutError(), UpstreamRateLimitError()])
def test_provider_failures_propagate_instead_of_returning_guesses(error):
    service = make_service(FakeProvider(error=error))

    with pytest.raises(type(error)):
        service.get_weather([req("c", at(13))], now=NOW)


def test_a_failed_lookup_is_not_cached_and_the_next_request_retries():
    failing = FakeProvider(error=UpstreamTimeoutError())
    cache = WeatherCacheService(ttl_seconds=60, cache=LocMemCache(f"svc-{uuid.uuid4()}", {}))
    with pytest.raises(UpstreamTimeoutError):
        WeatherCheckpointService(failing, cache).get_weather([req("c", at(13))], now=NOW)

    healthy = FakeProvider()
    (result,) = WeatherCheckpointService(healthy, cache).get_weather([req("c", at(13))], now=NOW)

    assert len(healthy.calls) == 1
    assert result.status == WeatherStatus.AVAILABLE
