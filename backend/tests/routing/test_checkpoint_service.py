from datetime import UTC, datetime, timedelta

import pytest

from apps.core.geo import meters_to_miles
from apps.routing.domain import EtaMethod, Route, RouteLeg, RouteStep, TravelSegment
from apps.routing.geometry import decode_polyline
from apps.routing.services.checkpoint_service import (
    build_segments,
    generate_checkpoints,
)
from tests.helpers import chain_segments, encode_polyline, make_segment, meridian_path

DEPARTURE = datetime(2026, 12, 10, 8, 0, 0, tzinfo=UTC)


def checkpoints_for(segments, interval, route_id="route-1"):
    return generate_checkpoints(
        route_id=route_id, segments=segments, departure_time=DEPARTURE, interval_miles=interval
    )


def distances(checkpoints):
    return [c.distance_from_origin_miles for c in checkpoints]


# --- Spacing ---------------------------------------------------------------


def test_300_mile_route_with_25_mile_interval_gives_25_to_300():
    checkpoints = checkpoints_for([make_segment(300, 5)], 25)

    assert distances(checkpoints) == [float(m) for m in range(25, 301, 25)]


@pytest.mark.parametrize("interval,expected_count", [(10, 10), (25, 4), (50, 2)])
def test_every_supported_interval_spaces_checkpoints_correctly(interval, expected_count):
    checkpoints = checkpoints_for([make_segment(100, 2)], interval)

    assert len(checkpoints) == expected_count
    assert distances(checkpoints) == [float(m) for m in range(interval, 101, interval)]


def test_distance_to_next_checkpoint_is_the_gap_and_none_for_the_last():
    checkpoints = checkpoints_for([make_segment(305, 5)], 25)

    assert [c.distance_to_next_miles for c in checkpoints[:-2]] == [25.0] * (len(checkpoints) - 2)
    assert checkpoints[-2].distance_to_next_miles == 5.0  # 300 -> destination at 305
    assert checkpoints[-1].distance_to_next_miles is None


def test_checkpoint_ids_are_unique_stable_and_carry_the_route_id():
    checkpoints = checkpoints_for([make_segment(100, 2)], 25, route_id="route-2")

    assert [c.checkpoint_id for c in checkpoints] == [f"route-2-cp-{i}" for i in range(1, 5)]
    assert {c.route_id for c in checkpoints} == {"route-2"}


def test_checkpoints_lie_along_the_route_geometry():
    segment = make_segment(200, 4, start_lat=30.0)
    checkpoints = checkpoints_for([segment], 100)

    start, end = segment.path[0], segment.path[-1]
    halfway = checkpoints[0].coordinates
    assert halfway.latitude == pytest.approx((start.latitude + end.latitude) / 2, abs=1e-4)
    assert checkpoints[-1].coordinates == end


# --- Destination inclusion & duplicate prevention -----------------------------


def test_destination_is_the_final_checkpoint_when_length_is_not_a_multiple():
    checkpoints = checkpoints_for([make_segment(305, 5)], 25)

    assert distances(checkpoints)[-2:] == [300.0, 305.0]
    assert checkpoints[-1].coordinates == make_segment(305, 5).path[-1]


def test_destination_is_not_duplicated_when_length_is_an_exact_multiple():
    checkpoints = checkpoints_for([make_segment(300, 5)], 25)

    assert distances(checkpoints).count(300.0) == 1
    assert len(checkpoints) == 12


def test_a_checkpoint_within_tolerance_of_the_destination_is_merged_into_it():
    # 300.005 mi is 0.005 mi past the 300 mi mark: effectively the same place.
    checkpoints = checkpoints_for([make_segment(300.005, 5)], 25)

    assert distances(checkpoints)[-2:] == [275.0, 300.005]
    assert len(checkpoints) == 12


def test_no_two_checkpoints_share_a_position_or_distance():
    checkpoints = checkpoints_for(chain_segments((120, 2), (181, 3)), 25)

    assert len(set(distances(checkpoints))) == len(checkpoints)
    assert len({(c.coordinates.latitude, c.coordinates.longitude) for c in checkpoints}) == len(checkpoints)
    assert distances(checkpoints) == sorted(distances(checkpoints))


def test_route_shorter_than_the_interval_has_only_the_destination():
    checkpoints = checkpoints_for([make_segment(12, 0.25)], 25)

    assert distances(checkpoints) == [12.0]
    assert checkpoints[0].distance_to_next_miles is None


def test_zero_length_route_yields_a_single_destination_checkpoint():
    stationary = TravelSegment(distance_m=0, duration_s=0, path=meridian_path(30, 0, points=2))

    checkpoints = checkpoints_for([stationary], 25)

    assert distances(checkpoints) == [0.0]
    assert checkpoints[0].arrival_time == DEPARTURE


# --- ETA calculation ------------------------------------------------------------


def test_arrival_times_on_a_uniform_segment_are_proportional_to_distance():
    checkpoints = checkpoints_for([make_segment(200, 4)], 50)

    elapsed = [(c.arrival_time - DEPARTURE) for c in checkpoints]
    assert elapsed == [timedelta(hours=1), timedelta(hours=2), timedelta(hours=3), timedelta(hours=4)]


def test_arrival_times_follow_segment_speeds_not_one_constant_speed():
    # 100 mi in 1 h (100 mph), then 100 mi in 2 h (50 mph). A constant-speed model would
    # put the 150 mi checkpoint at 2.25 h; per-segment timing puts it at exactly 2 h.
    checkpoints = checkpoints_for(chain_segments((100, 1), (100, 2)), 50)

    elapsed_hours = [(c.arrival_time - DEPARTURE).total_seconds() / 3600 for c in checkpoints]
    assert elapsed_hours == pytest.approx([0.5, 1.0, 2.0, 3.0])


def test_time_only_segments_such_as_stops_are_counted():
    # 50 mi / 1 h, a zero-distance 30-minute delay, then 50 mi / 1 h.
    delay = TravelSegment(distance_m=0, duration_s=1800, path=meridian_path(30.7, 0, points=2))
    first, _, last = chain_segments((50, 1), (0, 0), (50, 1))
    checkpoints = checkpoints_for([first, delay, last], 25)

    elapsed_hours = [(c.arrival_time - DEPARTURE).total_seconds() / 3600 for c in checkpoints]
    # 25 mi: 0.5 h; 50 mi: boundary belongs to the next segment (after the delay, 1.5 h);
    # 75 mi: 1.5 + 0.5; destination (100 mi): 1 + 0.5 + 1.
    assert elapsed_hours == pytest.approx([0.5, 1.5, 2.0, 2.5])


def test_arrival_time_keeps_the_departure_timezone_and_is_aware():
    checkpoints = checkpoints_for([make_segment(50, 1)], 50)

    assert checkpoints[-1].arrival_time == DEPARTURE + timedelta(hours=1)
    assert checkpoints[-1].arrival_time.tzinfo is not None


def test_a_naive_departure_time_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        generate_checkpoints(
            route_id="r", segments=[make_segment(50, 1)], departure_time=datetime(2026, 12, 10, 8, 0), interval_miles=25
        )


@pytest.mark.parametrize("interval", [0, -25])
def test_non_positive_interval_is_rejected(interval):
    with pytest.raises(ValueError):
        checkpoints_for([make_segment(50, 1)], interval)


# --- Building segments from route detail ---------------------------------------------


def step(miles, static_seconds, start_lat):
    path = meridian_path(start_lat, miles, points=2)
    return RouteStep(path=path, distance_m=miles * 1609.344, static_duration_s=static_seconds), path[-1].latitude


def make_leg(step_specs, *, duration_s, start_lat=30.0):
    steps = []
    lat = start_lat
    for miles, static_seconds in step_specs:
        built, lat = step(miles, static_seconds, lat)
        steps.append(built)
    total_miles = sum(m for m, _ in step_specs)
    path = meridian_path(start_lat, total_miles, points=3)
    return RouteLeg(
        path=path,
        distance_m=total_miles * 1609.344,
        duration_s=duration_s,
        static_duration_s=sum(s for _, s in step_specs),
        steps=tuple(steps),
    )


def make_route(legs, *, miles, seconds):
    path = meridian_path(30.0, miles, points=4)
    return Route(
        labels=(),
        description=None,
        distance_m=miles * 1609.344,
        duration_s=seconds,
        encoded_polyline=encode_polyline(path),
        path=path,
        legs=tuple(legs),
    )


def test_steps_are_used_and_scaled_to_the_traffic_aware_leg_duration():
    # Steps are 50 mi / 1800 s static and 50 mi / 1800 s static (3600 s total); the leg takes
    # 4500 s with traffic, so every step is stretched by 1.25.
    leg = make_leg([(50, 1800), (50, 1800)], duration_s=4500)
    route = make_route([leg], miles=100, seconds=4500)

    segments, method = build_segments(route)

    assert method == EtaMethod.STEPS
    assert [s.duration_s for s in segments] == pytest.approx([2250, 2250])
    assert sum(s.duration_s for s in segments) == pytest.approx(4500)


def test_unequal_step_speeds_survive_scaling():
    leg = make_leg([(10, 600), (90, 3000)], duration_s=3600)  # static 3600 -> factor 1.0
    route = make_route([leg], miles=100, seconds=3600)

    segments, _ = build_segments(route)

    assert [round(s.duration_s) for s in segments] == [600, 3000]


def test_leg_level_timing_is_used_when_steps_are_missing():
    leg = make_leg([(50, 1800), (50, 1800)], duration_s=4000)
    leg = RouteLeg(path=leg.path, distance_m=leg.distance_m, duration_s=4000, static_duration_s=3600, steps=())
    route = make_route([leg], miles=100, seconds=4000)

    segments, method = build_segments(route)

    assert method == EtaMethod.LEGS
    assert len(segments) == 1 and segments[0].duration_s == 4000


def test_a_step_without_a_duration_makes_that_leg_fall_back_to_leg_level():
    good = make_leg([(50, 1800)], duration_s=1800)
    broken_step = RouteStep(path=meridian_path(30.7, 50, points=2), distance_m=50 * 1609.344, static_duration_s=None)
    broken = RouteLeg(
        path=meridian_path(30.7, 50, points=2),
        distance_m=50 * 1609.344,
        duration_s=2000,
        static_duration_s=None,
        steps=(broken_step,),
    )
    route = make_route([good, broken], miles=100, seconds=3800)

    segments, method = build_segments(route)

    assert method == EtaMethod.MIXED
    assert len(segments) == 2


def test_missing_step_distance_is_derived_from_the_step_geometry():
    path = meridian_path(30.0, 40, points=3)
    leg = RouteLeg(
        path=path,
        distance_m=None,
        duration_s=2400,
        static_duration_s=2400,
        steps=(RouteStep(path=path, distance_m=None, static_duration_s=2400),),
    )
    route = make_route([leg], miles=40, seconds=2400)

    segments, method = build_segments(route)

    assert method == EtaMethod.STEPS
    assert meters_to_miles(segments[0].distance_m) == pytest.approx(40, rel=0.01)


def test_route_level_constant_speed_is_used_only_when_no_detail_exists():
    route = make_route([], miles=100, seconds=7200)

    segments, method = build_segments(route)

    assert method == EtaMethod.ROUTE
    assert len(segments) == 1 and segments[0].duration_s == 7200


def test_inconsistent_leg_detail_is_not_trusted():
    # Legs only cover 50 of the route's 100 miles (incomplete data): fall back to route level.
    leg = make_leg([(50, 1800)], duration_s=1800)
    route = make_route([leg], miles=100, seconds=3600)

    _, method = build_segments(route)

    assert method == EtaMethod.ROUTE


def test_checkpoints_from_real_decoded_geometry_work_end_to_end():
    path = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    leg_miles = 500.0
    segment = TravelSegment(distance_m=leg_miles * 1609.344, duration_s=8 * 3600, path=path)

    checkpoints = checkpoints_for([segment], 50)

    assert distances(checkpoints)[-1] == pytest.approx(500.0)
    assert checkpoints[-1].coordinates == path[-1]
    assert all(-90 <= c.coordinates.latitude <= 90 for c in checkpoints)
