import math

import pytest

from apps.core.geo import Coordinates, haversine_m, meters_to_miles, miles_to_meters


@pytest.mark.parametrize("lat,lng", [(0, 0), (90, 180), (-90, -180), (41.88, -87.63)])
def test_valid_coordinates_are_accepted(lat, lng):
    point = Coordinates(lat, lng)

    assert (point.latitude, point.longitude) == (lat, lng)


@pytest.mark.parametrize(
    "lat,lng",
    [(90.0001, 0), (-90.0001, 0), (0, 180.0001), (0, -180.0001), (math.nan, 0), (0, math.inf)],
)
def test_out_of_range_or_non_finite_coordinates_are_rejected(lat, lng):
    with pytest.raises(ValueError):
        Coordinates(lat, lng)


def test_haversine_is_zero_for_identical_points():
    point = Coordinates(40.0, -100.0)

    assert haversine_m(point, point) == 0


def test_haversine_one_degree_of_latitude_is_about_111_km():
    distance = haversine_m(Coordinates(0, 0), Coordinates(1, 0))

    assert distance == pytest.approx(111_195, abs=50)


def test_haversine_is_symmetric():
    a, b = Coordinates(41.88, -87.63), Coordinates(39.74, -104.99)

    assert haversine_m(a, b) == pytest.approx(haversine_m(b, a))


def test_mile_conversions_round_trip():
    assert miles_to_meters(1) == 1609.344
    assert meters_to_miles(miles_to_meters(25)) == pytest.approx(25)
