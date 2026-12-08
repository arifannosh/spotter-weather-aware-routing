import pytest
from django.core.cache.backends.locmem import LocMemCache

from apps.core.geo import Coordinates
from apps.weather.services.weather_cache_service import WeatherCacheService
from tests.helpers import hourly_series

SERIES = hourly_series(1_800_000_000, 24, wind=10.0)


@pytest.fixture
def cache():
    backend = LocMemCache("weather-test", {})
    backend.clear()
    return WeatherCacheService(ttl_seconds=60, cache=backend)


def test_a_stored_series_is_returned():
    point = Coordinates(41.88, -87.63)
    cache = WeatherCacheService(ttl_seconds=60, cache=LocMemCache("t1", {}))

    cache.put(point, 2_000_000_000, SERIES)

    assert cache.get(point, 2_000_000_000) == SERIES


def test_an_unknown_point_is_a_miss(cache):
    assert cache.get(Coordinates(1.0, 2.0), 0) is None


def test_an_entry_whose_window_is_too_short_is_a_miss_not_a_truncated_hit(cache):
    point = Coordinates(41.88, -87.63)
    cache.put(point, 1_000, SERIES)

    assert cache.get(point, 1_000) == SERIES
    assert cache.get(point, 1_001) is None


def test_a_longer_cached_window_satisfies_a_shorter_request(cache):
    point = Coordinates(41.88, -87.63)
    cache.put(point, 5_000, SERIES)

    assert cache.get(point, 1_000) == SERIES


def test_coordinates_snap_to_a_one_kilometre_grid():
    assert WeatherCacheService.grid_point(Coordinates(41.8781, -87.6298)) == Coordinates(41.88, -87.63)


def test_nearby_points_in_the_same_cell_share_an_entry(cache):
    cache.put(WeatherCacheService.grid_point(Coordinates(41.8781, -87.6298)), 10, SERIES)

    assert cache.get(WeatherCacheService.grid_point(Coordinates(41.8801, -87.6321)), 10) == SERIES
    assert cache.get(WeatherCacheService.grid_point(Coordinates(41.9301, -87.6298)), 10) is None


def test_negative_zero_does_not_create_a_second_key(cache):
    tiny_negative = WeatherCacheService.grid_point(Coordinates(-0.001, 0.001))
    zero = WeatherCacheService.grid_point(Coordinates(0.0, 0.0))

    assert WeatherCacheService._key(tiny_negative) == WeatherCacheService._key(zero)


def test_a_failing_cache_backend_degrades_to_a_miss_instead_of_an_error():
    class BrokenCache:
        def get(self, *args, **kwargs):
            raise ConnectionError("cache down")

        def set(self, *args, **kwargs):
            raise ConnectionError("cache down")

    broken = WeatherCacheService(ttl_seconds=60, cache=BrokenCache())  # type: ignore[arg-type]
    point = Coordinates(1.0, 2.0)

    broken.put(point, 10, SERIES)  # must not raise
    assert broken.get(point, 10) is None
