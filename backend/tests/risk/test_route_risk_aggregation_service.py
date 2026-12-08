import math

import pytest

from apps.risk.domain import CheckpointRisk, CheckpointRiskInput, RiskLevel, RouteRiskInput, WeatherReading
from apps.risk.services.risk_calculation_service import calculate_route_risk
from apps.risk.services.route_risk_aggregation_service import aggregate_route, represented_stretches

L, M, H, S, NT = RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.SEVERE, RiskLevel.NO_TRAVEL


def cp(distance: float, level: RiskLevel | None, checkpoint_id: str | None = None) -> CheckpointRisk:
    """A checkpoint that already has its level; aggregation only needs distance and level."""
    return CheckpointRisk(
        checkpoint_id=checkpoint_id or f"cp-{distance}",
        distance_from_origin_miles=distance,
        assessed=level is not None,
        hazards=(),
        level=level,
        governing_hazards=(),
        explanation="",
    )


def aggregate(distances_and_levels, duration=3600.0):
    return aggregate_route(route_id="route-1", duration_seconds=duration, checkpoints=[cp(d, lv) for d, lv in distances_and_levels])


# --- Which road each checkpoint stands for ----------------------------------------------------------------------


def test_stretches_split_the_road_halfway_between_checkpoints():
    assert represented_stretches([25, 50, 75]) == [(0, 37.5), (37.5, 62.5), (62.5, 75)]


def test_a_short_last_gap_gets_a_short_last_stretch():
    assert represented_stretches([25, 50, 55]) == [(0, 37.5), (37.5, 52.5), (52.5, 55)]


def test_a_single_checkpoint_stands_for_the_whole_route():
    assert represented_stretches([12.5]) == [(0, 12.5)]


@pytest.mark.parametrize("distances", [[10], [25, 50, 75, 100], [10, 20, 21, 300], [0.5, 0.9]])
def test_stretches_tile_the_route_exactly_once(distances):
    stretches = represented_stretches(distances)

    assert stretches[0][0] == 0 and stretches[-1][1] == distances[-1]
    assert all(a_end == b_start for (_, a_end), (b_start, _) in zip(stretches, stretches[1:]))
    assert sum(end - start for start, end in stretches) == pytest.approx(distances[-1])


@pytest.mark.parametrize("bad", [[], [0, 10], [-5, 10], [25, 25], [25, 20], [10, math.nan], [math.inf]])
def test_distances_must_be_positive_finite_and_strictly_increasing(bad):
    with pytest.raises(ValueError):
        represented_stretches(bad)


# --- Miles at each level -----------------------------------------------------------------------------------------


def test_miles_at_each_level_come_from_distance_not_from_a_count_of_checkpoints():
    summary = aggregate([(25, L), (50, M), (75, S), (100, H)]).summary

    assert summary.miles_by_level == {L: 37.5, M: 25.0, H: 12.5, S: 25.0, NT: 0.0}
    assert summary.total_distance_miles == 100


def test_a_tiny_last_gap_does_not_count_as_a_full_checkpoint_share():
    # Three checkpoints, one third of them Severe, but the Severe one stands for only half a mile.
    summary = aggregate([(25, L), (50, L), (51, S)]).summary

    assert summary.miles_by_level[S] == 0.5
    assert summary.miles_by_level[L] == 50.5
    assert summary.total_distance_miles == 51


def test_the_levels_always_add_up_to_the_route_length():
    summary = aggregate([(10, L), (20, M), (30, H), (45, S), (47, NT), (80, L)]).summary

    assert sum(summary.miles_by_level.values()) + summary.unknown_miles == pytest.approx(80, abs=0.01)


def test_every_level_is_present_even_when_it_has_no_miles():
    summary = aggregate([(10, L)]).summary

    assert set(summary.miles_by_level) == set(RiskLevel)
    assert summary.miles_by_level[NT] == 0.0


def test_no_travel_miles_and_the_unsafe_flag():
    summary = aggregate([(25, L), (50, NT), (75, L)]).summary

    assert summary.miles_by_level[NT] == 25.0
    assert summary.has_no_travel and summary.highest_level == NT


def test_a_route_without_no_travel_is_not_flagged():
    summary = aggregate([(25, L), (50, S)]).summary

    assert not summary.has_no_travel and summary.highest_level == S


# --- Weighted average -----------------------------------------------------------------------------------------------


def test_average_risk_is_weighted_by_distance_on_the_documented_scale():
    # 37.5 mi Low(1), 25 mi Moderate(2), 25 mi Severe(4), 12.5 mi High(3) over 100 miles.
    summary = aggregate([(25, L), (50, M), (75, S), (100, H)]).summary

    assert summary.average_risk == pytest.approx((37.5 * 1 + 25 * 2 + 25 * 4 + 12.5 * 3) / 100) == 2.25


def test_the_average_uses_miles_so_the_same_levels_can_average_differently():
    even = aggregate([(25, L), (50, S)]).summary  # stretches 37.5 and 12.5 -> mostly Low
    uneven = aggregate([(25, L), (26, S)]).summary  # stretches 25.5 and 0.5

    assert even.average_risk == pytest.approx((37.5 + 12.5 * 4) / 50)
    assert uneven.average_risk == pytest.approx((25.5 + 0.5 * 4) / 26, abs=0.001)
    assert even.average_risk != uneven.average_risk


def test_a_uniform_route_averages_to_its_level():
    assert aggregate([(25, H), (50, H), (75, H)]).summary.average_risk == 3.0


def test_the_average_is_rounded_to_three_decimals():
    assert aggregate([(25, L), (50, L), (51, S)]).summary.average_risk == 1.029


# --- Missing forecasts ---------------------------------------------------------------------------------------------


def test_stretches_without_a_forecast_are_unknown_and_never_counted_as_low():
    summary = aggregate([(10, L), (20, None), (30, H)]).summary

    assert summary.unknown_miles == 10.0
    assert summary.miles_by_level[L] == 15.0 and summary.miles_by_level[H] == 5.0
    assert summary.assessed_miles == 20.0
    assert summary.weather_complete is False


def test_unknown_miles_stay_out_of_the_average():
    summary = aggregate([(10, L), (20, None), (30, H)]).summary

    assert summary.average_risk == pytest.approx((15 * 1 + 5 * 3) / 20) == 1.5


def test_a_route_with_no_forecast_at_all_has_no_average_and_no_level():
    summary = aggregate([(10, None), (20, None)]).summary

    assert summary.average_risk is None and summary.highest_level is None
    assert summary.assessed_miles == 0 and summary.unknown_miles == 20


def test_a_fully_forecast_route_is_complete():
    assert aggregate([(10, L), (20, M)]).summary.weather_complete is True


# --- Pass-through ---------------------------------------------------------------------------------------------------


def test_each_checkpoint_is_annotated_with_the_stretch_it_represents():
    result = aggregate([(25, L), (50, M), (55, S)])

    assert [(c.represented_from_miles, c.represented_to_miles) for c in result.checkpoints] == [(0, 37.5), (37.5, 52.5), (52.5, 55)]
    assert [c.checkpoint_id for c in result.checkpoints] == ["cp-25", "cp-50", "cp-55"]


def test_duration_and_route_id_are_carried_through():
    summary = aggregate_route(route_id="route-7", duration_seconds=18_000.0, checkpoints=[cp(25, L)]).summary

    assert (summary.route_id, summary.duration_seconds) == ("route-7", 18_000.0)


# --- The whole calculation from weather values ---------------------------------------------------------------------------


def test_a_route_is_scored_from_raw_weather_and_load_end_to_end():
    route = RouteRiskInput(
        route_id="route-1",
        duration_seconds=7200,
        checkpoints=(
            CheckpointRiskInput("a", 25, WeatherReading(10, 0, 0)),
            CheckpointRiskInput("b", 50, WeatherReading(40, 0, 0)),  # High, Severe if the load is over 40,000 lb
            CheckpointRiskInput("c", 75, None, "its arrival time is beyond the forecast range"),
        ),
    )

    light = calculate_route_risk(route, 20_000).summary
    heavy = calculate_route_risk(route, 41_000).summary

    assert (light.miles_by_level[L], light.miles_by_level[H], light.miles_by_level[S]) == (37.5, 25.0, 0.0)
    assert (heavy.miles_by_level[L], heavy.miles_by_level[H], heavy.miles_by_level[S]) == (37.5, 0.0, 25.0)
    assert light.unknown_miles == heavy.unknown_miles == 12.5
