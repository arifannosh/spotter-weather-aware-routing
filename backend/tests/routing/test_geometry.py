import pytest

from apps.core.geo import Coordinates
from apps.routing.geometry import decode_polyline, path_length_m, point_along_path
from tests.helpers import DOCUMENTED_ROUTES_EXAMPLE, encode_polyline, meridian_path


def test_decodes_googles_published_polyline_algorithm_example():
    # The worked example from Google's "Encoded Polyline Algorithm Format" documentation.
    points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")

    assert [(p.latitude, p.longitude) for p in points] == [
        (38.5, -120.2),
        (40.7, -120.95),
        (43.252, -126.453),
    ]


def test_documented_routes_api_polyline_matches_its_documented_distance():
    # Real example from the Routes API docs: distanceMeters 772 for this polyline.
    route = DOCUMENTED_ROUTES_EXAMPLE["routes"][0]

    path = decode_polyline(route["polyline"]["encodedPolyline"])

    assert len(path) >= 2
    assert path_length_m(path) == pytest.approx(route["distanceMeters"], rel=0.02)


def test_encode_then_decode_round_trips():
    original = meridian_path(35.0, 120, points=6, lng=-97.25)

    decoded = decode_polyline(encode_polyline(original))

    assert len(decoded) == len(original)
    for a, b in zip(original, decoded):
        assert a.latitude == pytest.approx(b.latitude, abs=1e-5)
        assert a.longitude == pytest.approx(b.longitude, abs=1e-5)


def test_empty_polyline_decodes_to_no_points():
    assert decode_polyline("") == ()


@pytest.mark.parametrize(
    "corrupt",
    ["_p~iF~ps|U_ulLnnqC_mqNvxq`", "_p~iF~ps|U _ulLnnqC", "\x7f\x7f\x7f"],
    ids=["truncated", "space-character", "out-of-range-char"],
)
def test_corrupt_polyline_is_rejected_not_guessed(corrupt):
    with pytest.raises(ValueError):
        decode_polyline(corrupt)


def test_path_length_of_one_degree_of_latitude():
    path = (Coordinates(10.0, 20.0), Coordinates(11.0, 20.0))

    assert path_length_m(path) == pytest.approx(111_195, abs=50)


def test_path_length_of_degenerate_paths_is_zero():
    assert path_length_m(()) == 0
    assert path_length_m((Coordinates(1, 1),)) == 0


def test_point_along_path_endpoints_and_midpoint():
    path = (Coordinates(0.0, 0.0), Coordinates(2.0, 0.0))

    assert point_along_path(path, 0) == path[0]
    assert point_along_path(path, 1) == path[-1]
    assert point_along_path(path, 0.5).latitude == pytest.approx(1.0, abs=1e-6)


def test_point_along_path_follows_vertices_not_the_chord():
    # Segment lengths 1 : 3 (degrees of latitude), so 25% of the length is exactly the middle vertex.
    path = (Coordinates(0.0, 0.0), Coordinates(1.0, 0.0), Coordinates(4.0, 0.0))

    point = point_along_path(path, 0.25)

    assert point.latitude == pytest.approx(1.0, abs=1e-6)


def test_point_along_path_clamps_the_fraction():
    path = (Coordinates(0.0, 0.0), Coordinates(2.0, 0.0))

    assert point_along_path(path, -0.5) == path[0]
    assert point_along_path(path, 1.5) == path[-1]


def test_point_along_path_handles_single_point_and_zero_length_paths():
    single = (Coordinates(5.0, 5.0),)
    stationary = (Coordinates(5.0, 5.0), Coordinates(5.0, 5.0))

    assert point_along_path(single, 0.7) == single[0]
    assert point_along_path(stationary, 0.7) == stationary[0]


def test_point_along_empty_path_is_an_error():
    with pytest.raises(ValueError):
        point_along_path((), 0.5)
