import math

import pytest

from apps.risk.domain import RiskLevel
from apps.risk.services.load_risk_service import LOAD_RULES, applicable_load_rule

HEAVY_NO_TRAVEL = "wind_45_54_over_30000_lb"
VERY_HEAVY_SEVERE = "wind_35_44_over_40000_lb"
ANY_LOAD_NO_TRAVEL = "wind_55_plus_any_load"


def rule_id(wind, load):
    rule = applicable_load_rule(wind, load)
    return None if rule is None else rule.rule_id


def test_the_three_rules_from_the_brief_are_the_only_rules():
    assert {r.rule_id: (r.level, r.heavier_than_lb) for r in LOAD_RULES} == {
        ANY_LOAD_NO_TRAVEL: (RiskLevel.NO_TRAVEL, None),
        HEAVY_NO_TRAVEL: (RiskLevel.NO_TRAVEL, 30_000),
        VERY_HEAVY_SEVERE: (RiskLevel.SEVERE, 40_000),
    }


# Rule 1: wind of 55 mph or more is No Travel for ANY load


@pytest.mark.parametrize("load", [0, 1, 10_000, 30_000, 40_000, 80_000, 200_000])
@pytest.mark.parametrize("wind", [55, 55.001, 70, 120])
def test_wind_of_55_or_more_is_no_travel_for_any_load(wind, load):
    assert rule_id(wind, load) == ANY_LOAD_NO_TRAVEL


def test_just_under_55_mph_is_not_covered_by_the_any_load_rule():
    assert rule_id(54.999, 0) is None


# Rule 2: wind 45-54 mph AND load over 30,000 lb is No Travel


@pytest.mark.parametrize("wind", [45, 45.001, 50, 54, 54.999])
def test_heavy_loads_in_45_to_54_mph_wind_are_no_travel(wind):
    assert rule_id(wind, 30_001) == HEAVY_NO_TRAVEL
    assert rule_id(wind, 80_000) == HEAVY_NO_TRAVEL


@pytest.mark.parametrize("wind", [45, 50, 54.999])
@pytest.mark.parametrize("load", [0, 10_000, 29_999, 30_000])
def test_a_load_of_exactly_30000_or_less_is_not_over_the_limit(wind, load):
    assert rule_id(wind, load) is None


def test_the_30000_lb_rule_does_not_apply_below_45_mph():
    assert rule_id(44.999, 90_000) != HEAVY_NO_TRAVEL


# Rule 3: wind 35-44 mph AND load over 40,000 lb is Severe


@pytest.mark.parametrize("wind", [35, 35.001, 40, 44, 44.999])
def test_very_heavy_loads_in_35_to_44_mph_wind_are_severe(wind):
    assert rule_id(wind, 40_001) == VERY_HEAVY_SEVERE
    assert rule_id(wind, 80_000) == VERY_HEAVY_SEVERE


@pytest.mark.parametrize("wind", [35, 40, 44.999])
@pytest.mark.parametrize("load", [0, 20_000, 30_001, 39_999, 40_000])
def test_a_load_of_exactly_40000_or_less_is_not_over_the_limit(wind, load):
    assert rule_id(wind, load) is None


def test_the_40000_lb_rule_does_not_apply_below_35_mph():
    assert rule_id(34.999, 90_000) is None
    assert rule_id(10, 90_000) is None


# Rules never conflict at a boundary


def test_the_wind_ranges_hand_over_cleanly_at_45_and_55():
    # 44.999 -> Severe rule; 45 -> No Travel rule (heavy load); 54.999 -> still heavy-load rule; 55 -> any load.
    assert rule_id(44.999, 50_000) == VERY_HEAVY_SEVERE
    assert rule_id(45, 50_000) == HEAVY_NO_TRAVEL
    assert rule_id(54.999, 50_000) == HEAVY_NO_TRAVEL
    assert rule_id(55, 50_000) == ANY_LOAD_NO_TRAVEL


@pytest.mark.parametrize("load", [-1, math.nan, math.inf, -math.inf])
def test_impossible_loads_are_rejected(load):
    with pytest.raises(ValueError):
        applicable_load_rule(40, load)
