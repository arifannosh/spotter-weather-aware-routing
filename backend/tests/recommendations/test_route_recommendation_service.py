import random

import pytest

from apps.recommendations.domain import RecommendationStatus, RouteCandidate, RouteStatus
from apps.recommendations.services.route_recommendation_service import recommend
from apps.risk.domain import RiskLevel, RouteRiskSummary


def candidate(
    number: int,
    *,
    low=0.0,
    moderate=0.0,
    high=0.0,
    severe=0.0,
    no_travel=0.0,
    unknown=0.0,
    hours=5.0,
    average=None,
) -> RouteCandidate:
    """A route described by its miles at each level. Average risk is derived unless given explicitly."""
    miles = {
        RiskLevel.LOW: low,
        RiskLevel.MODERATE: moderate,
        RiskLevel.HIGH: high,
        RiskLevel.SEVERE: severe,
        RiskLevel.NO_TRAVEL: no_travel,
    }
    assessed = sum(miles.values())
    derived = sum(int(level) * m for level, m in miles.items()) / assessed if assessed else None
    present = [level for level, m in miles.items() if m > 0]
    summary = RouteRiskSummary(
        route_id=f"route-{number}",
        total_distance_miles=assessed + unknown,
        duration_seconds=hours * 3600,
        miles_by_level=miles,
        unknown_miles=unknown,
        assessed_miles=assessed,
        average_risk=average if average is not None else derived,
        highest_level=max(present) if present else None,
    )
    return RouteCandidate(route_id=f"route-{number}", name=f"Route {number}", summary=summary)


def verdict(result, number):
    return next(v for v in result.verdicts if v.route_id == f"route-{number}")


# --- The four ranking criteria, in order -----------------------------------------------------------------------------


def test_fewest_severe_miles_wins_even_when_everything_else_is_worse():
    safer = candidate(1, low=100, moderate=100, high=100, severe=0, hours=9.0)  # slow, lots of High
    faster = candidate(2, low=290, severe=10, hours=4.0)  # fast, nearly all Low, but Severe miles

    result = recommend([faster, safer])

    assert result.recommended_route_id == "route-1"
    assert "fewest Severe-risk miles" in result.deciding_factor


def test_with_equal_severe_miles_the_fewest_high_miles_wins():
    a = candidate(1, low=200, high=20, severe=10, average=1.1, hours=4.0)
    b = candidate(2, low=200, high=5, severe=10, average=1.9, hours=6.0)  # worse average and slower

    result = recommend([a, b])

    assert result.recommended_route_id == "route-2"
    assert "same Severe-risk miles as Route 1 but fewer High-risk miles (5.0 miles against 20.0 miles)" in result.deciding_factor


def test_with_equal_severe_and_high_miles_the_lowest_average_risk_wins():
    a = candidate(1, low=100, moderate=100, high=5, severe=5, average=1.9, hours=4.0)
    b = candidate(2, low=180, moderate=20, high=5, severe=5, average=1.2, hours=6.0)  # slower

    result = recommend([a, b])

    assert result.recommended_route_id == "route-2"
    assert "matches Route 1 on Severe and High-risk miles but has a lower average risk (1.20 against 1.90)" in result.deciding_factor


def test_with_equal_risk_on_every_measure_the_shortest_time_wins():
    a = candidate(1, low=300, hours=5.5)
    b = candidate(2, low=300, hours=5.0)

    result = recommend([a, b])

    assert result.recommended_route_id == "route-2"
    assert "matches Route 1 on risk and is quicker (5 h 00 min against 5 h 30 min)" in result.deciding_factor


def test_the_message_explains_why_a_quicker_route_was_not_chosen():
    quick_but_risky = candidate(1, low=290, severe=10, hours=4.0)
    chosen = candidate(2, low=300, hours=5.0)
    slow_and_safe = candidate(3, low=300, hours=7.0)

    message = recommend([quick_but_risky, chosen, slow_and_safe]).message

    assert message.startswith("Route 2 is recommended: ")
    assert "Route 1 is quicker but ranks lower: more Severe-risk miles than Route 2 (10.0 miles against 0.0 miles)." in message
    assert "Route 3 is quicker" not in message  # slower routes need no such explanation


def test_the_message_has_no_quicker_but_sentence_when_the_winner_is_also_the_quickest():
    message = recommend([candidate(1, low=300, hours=4.0), candidate(2, low=290, severe=10, hours=5.0)]).message

    assert "quicker but ranks lower" not in message


def test_a_complete_tie_keeps_the_first_route_listed():
    result = recommend([candidate(1, low=300), candidate(2, low=300), candidate(3, low=300)])

    assert result.recommended_route_id == "route-1"
    assert "first route listed" in result.deciding_factor


def test_the_order_of_the_input_does_not_change_the_winner_when_routes_differ():
    routes = [
        candidate(1, low=290, severe=10, hours=4.0),
        candidate(2, low=300, hours=6.0, average=1.0),
        candidate(3, low=250, high=50, hours=5.0),
        candidate(4, low=300, hours=5.0, average=1.0),
    ]
    rng = random.Random(7)
    for _ in range(20):
        rng.shuffle(routes)
        assert recommend(routes).recommended_route_id == "route-4"


def test_float_noise_does_not_decide_a_tie():
    a = candidate(1, low=290, severe=0.1 + 0.2, hours=5.0)
    b = candidate(2, low=290, severe=0.3, hours=4.0)  # equal Severe miles; faster

    assert recommend([a, b]).recommended_route_id == "route-2"


def test_ranks_and_statuses_follow_the_order_of_preference():
    result = recommend([candidate(1, low=290, severe=10), candidate(2, low=300), candidate(3, low=280, high=20)])

    assert [(v.route_id, v.status, v.rank) for v in result.verdicts] == [
        ("route-1", RouteStatus.ALTERNATIVE, 3),
        ("route-2", RouteStatus.RECOMMENDED, 1),
        ("route-3", RouteStatus.ALTERNATIVE, 2),
    ]


def test_verdicts_come_back_in_the_order_the_routes_were_given():
    result = recommend([candidate(3, low=300, hours=9), candidate(1, low=300, hours=4), candidate(2, low=300, hours=6)])

    assert [v.route_id for v in result.verdicts] == ["route-3", "route-1", "route-2"]


def test_route_names_keep_their_capital_letters_in_every_reason():
    result = recommend([candidate(1, low=300, severe=0), candidate(2, low=290, severe=10)])

    reason = verdict(result, 2).reason
    assert reason.startswith("More Severe-risk miles than Route 1")
    assert "route 1" not in reason


# --- Unsafe routes (No Travel) -----------------------------------------------------------------------------------------


def test_a_route_with_no_travel_is_never_recommended_even_if_it_is_otherwise_the_best():
    perfect_but_closed = candidate(1, low=290, no_travel=10, hours=3.0)
    worse_but_open = candidate(2, low=100, moderate=100, high=100, hours=8.0)

    result = recommend([perfect_but_closed, worse_but_open])

    assert result.recommended_route_id == "route-2"
    assert verdict(result, 1).status == RouteStatus.UNSAFE and verdict(result, 1).rank is None
    assert "10.0 miles are rated No Travel" in verdict(result, 1).reason
    assert "Route 1 is unavailable" in result.message


def test_one_open_route_among_unsafe_ones_is_recommended_as_the_only_option():
    result = recommend([candidate(1, no_travel=5, low=295), candidate(2, low=300), candidate(3, no_travel=1, low=299)])

    assert result.recommended_route_id == "route-2"
    assert result.deciding_factor == "it is the only route without No Travel conditions"
    assert "Route 1 and Route 3 are unavailable" in result.message


def test_when_every_route_has_no_travel_there_is_no_safe_route_and_nothing_is_recommended():
    result = recommend([candidate(1, low=290, no_travel=10), candidate(2, low=250, no_travel=50)])

    assert result.status == RecommendationStatus.NO_SAFE_ROUTE
    assert result.recommended_route_id is None and result.deciding_factor is None
    assert result.message.startswith("No safe route")
    assert all(v.status == RouteStatus.UNSAFE for v in result.verdicts)


def test_a_single_route_with_no_travel_is_no_safe_route():
    result = recommend([candidate(1, low=290, no_travel=10)])

    assert result.status == RecommendationStatus.NO_SAFE_ROUTE and result.recommended_route_id is None


def test_a_single_safe_route_is_recommended_as_the_only_route():
    result = recommend([candidate(1, low=300)])

    assert result.status == RecommendationStatus.RECOMMENDED and result.recommended_route_id == "route-1"
    assert result.deciding_factor == "it is the only route available"


# --- Missing forecasts ------------------------------------------------------------------------------------------------------


def test_a_route_with_no_forecast_is_never_recommended_over_a_measured_one():
    unknown = candidate(1, unknown=300, hours=3.0)  # nothing is known about it
    measured = candidate(2, low=100, high=100, severe=100, hours=9.0)  # known to be poor

    result = recommend([unknown, measured])

    assert result.recommended_route_id == "route-2"
    assert verdict(result, 1).status == RouteStatus.NOT_ASSESSED
    assert "could not be assessed" in result.message


def test_when_no_route_has_a_forecast_nothing_is_recommended():
    result = recommend([candidate(1, unknown=300), candidate(2, unknown=310)])

    assert result.status == RecommendationStatus.WEATHER_UNAVAILABLE
    assert result.recommended_route_id is None
    assert "cannot be assessed" in result.message


def test_unsafe_plus_not_assessed_is_not_reported_as_no_safe_route():
    result = recommend([candidate(1, low=290, no_travel=10), candidate(2, unknown=300)])

    assert result.status == RecommendationStatus.WEATHER_UNAVAILABLE
    assert result.recommended_route_id is None
    assert "Route 1 has No Travel conditions" in result.message


def test_gaps_in_the_forecast_of_a_recommended_route_are_called_out_as_a_caveat():
    result = recommend([candidate(1, low=240, unknown=60, hours=4.0), candidate(2, low=300, hours=5.0)])

    assert result.recommended_route_id == "route-1"  # ranked on the miles that are known
    assert result.caveats == (
        "Route 1: no weather forecast for 60.0 miles of its 300.0 miles; the risk on those miles is not assessed.",
    )


def test_complete_forecasts_have_no_caveats():
    assert recommend([candidate(1, low=300), candidate(2, low=300, hours=6)]).caveats == ()


# --- Input checks ---------------------------------------------------------------------------------------------------------------


def test_no_routes_is_an_error():
    with pytest.raises(ValueError):
        recommend([])


def test_duplicate_route_ids_are_an_error():
    with pytest.raises(ValueError):
        recommend([candidate(1, low=300), candidate(1, low=300)])
