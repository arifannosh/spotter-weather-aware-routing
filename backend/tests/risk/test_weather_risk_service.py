import itertools
import math

import pytest

from apps.risk.domain import Hazard, RiskLevel, WeatherReading
from apps.risk.services.weather_risk_service import assess_checkpoint, classify_rain, classify_snow, classify_wind

L, M, H, S, NT = RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.SEVERE, RiskLevel.NO_TRAVEL

# Each list is: (value, expected level), with the value just below, exactly on and just above every edge.
WIND_CASES = [
    (0, L), (10, L), (24.999, L),
    (25, M), (30, M), (34.999, M),
    (35, H), (40, H), (44.999, H),
    (45, S), (50, S), (54.999, S),
    (55, NT), (55.001, NT), (80, NT), (200, NT),
]  # fmt: skip
RAIN_CASES = [
    (0, L), (0.05, L), (0.099, L),
    (0.10, M), (0.2, M), (0.249, M),
    (0.25, H), (0.4, H), (0.499, H),
    (0.50, S), (0.75, S), (1.00, S),  # exactly 1.00 is still Severe
    (1.001, NT), (2, NT), (10, NT),
]  # fmt: skip
SNOW_CASES = [
    (0, L), (0.25, L), (0.499, L),
    (0.5, M), (0.75, M), (0.999, M),
    (1.0, H), (1.5, H), (1.999, H),
    (2.0, S), (2.5, S), (3.0, S),  # exactly 3.0 is still Severe
    (3.001, NT), (5, NT), (12, NT),
]  # fmt: skip


@pytest.mark.parametrize("value,expected", WIND_CASES)
def test_wind_thresholds(value, expected):
    assert classify_wind(value) == expected


@pytest.mark.parametrize("value,expected", RAIN_CASES)
def test_rain_thresholds(value, expected):
    assert classify_rain(value) == expected


@pytest.mark.parametrize("value,expected", SNOW_CASES)
def test_snow_thresholds(value, expected):
    assert classify_snow(value) == expected


@pytest.mark.parametrize("classify", [classify_wind, classify_rain, classify_snow])
@pytest.mark.parametrize("bad", [-0.001, -5, math.nan, math.inf, -math.inf])
def test_impossible_values_are_rejected_instead_of_scored(classify, bad):
    with pytest.raises(ValueError):
        classify(bad)


def test_risk_levels_have_the_documented_scores_labels_and_keys():
    assert [int(level) for level in RiskLevel] == [1, 2, 3, 4, 5]
    assert [level.label for level in RiskLevel] == ["Low", "Moderate", "High", "Severe", "No Travel"]
    assert [level.key for level in RiskLevel] == ["low", "moderate", "high", "severe", "no_travel"]


# --- One checkpoint: highest hazard wins, every hazard stays visible ------------------------------------------


def assess(wind=0.0, rain=0.0, snow=0.0, load=0.0, **kwargs):
    return assess_checkpoint(
        checkpoint_id="cp-1",
        distance_from_origin_miles=25.0,
        reading=WeatherReading(wind, rain, snow),
        load_weight_lb=load,
        **kwargs,
    )


def test_calm_weather_is_low_with_every_hazard_governing():
    risk = assess(wind=10, rain=0, snow=0)

    assert risk.assessed and risk.level == L
    assert set(risk.governing_hazards) == {Hazard.WIND, Hazard.RAIN, Hazard.SNOW}
    assert risk.explanation.startswith("Low risk")


def test_the_checkpoint_takes_the_highest_hazard_level():
    risk = assess(wind=30, rain=0.30, snow=2.5)  # Moderate, High, Severe

    assert risk.level == S
    assert risk.governing_hazards == (Hazard.SNOW,)


def test_every_hazard_keeps_its_own_classification():
    risk = assess(wind=30, rain=0.30, snow=2.5)

    by_hazard = {h.hazard: h for h in risk.hazards}
    assert [h.hazard for h in risk.hazards] == [Hazard.WIND, Hazard.RAIN, Hazard.SNOW]
    assert by_hazard[Hazard.WIND].level == M and by_hazard[Hazard.WIND].value == 30
    assert by_hazard[Hazard.RAIN].level == H and by_hazard[Hazard.RAIN].unit == "in/h"
    assert by_hazard[Hazard.SNOW].level == S and by_hazard[Hazard.SNOW].weather_level == S
    assert all(h.load_rule is None for h in risk.hazards)


def test_hazards_tied_at_the_top_are_all_reported_as_governing():
    risk = assess(wind=40, rain=0.30, snow=0.0)  # High, High, Low

    assert risk.level == H
    assert risk.governing_hazards == (Hazard.WIND, Hazard.RAIN)


def test_one_hazard_is_enough_to_make_the_checkpoint_no_travel():
    assert assess(wind=5, rain=1.5, snow=0).level == NT
    assert assess(wind=5, rain=0, snow=3.5).level == NT
    assert assess(wind=60, rain=0, snow=0).level == NT


def test_the_checkpoint_level_matches_an_independent_oracle_for_every_combination():
    wind_values, rain_values, snow_values = [0, 25, 35, 45, 55], [0, 0.10, 0.25, 0.50, 1.001], [0, 0.5, 1.0, 2.0, 3.001]

    def oracle(value, edges):
        return 1 + sum(value >= edge for edge in edges)

    for wind, rain, snow in itertools.product(wind_values, rain_values, snow_values):
        expected = max(oracle(wind, [25, 35, 45, 55]), oracle(rain, [0.10, 0.25, 0.50, 1.0001]), oracle(snow, [0.5, 1.0, 2.0, 3.0001]))
        assert assess(wind=wind, rain=rain, snow=snow).level == expected, (wind, rain, snow)


# --- Explanation ------------------------------------------------------------------------------------------------


def test_the_explanation_names_the_governing_hazard_its_value_and_its_range():
    text = assess(wind=38.2, rain=0.12, snow=0).explanation

    assert text.startswith("High risk: wind 38.2 mph is High (35 to 44 mph).")
    assert "Other conditions" in text and "rain 0.12 in/h is Moderate" in text and "snow 0 in/h is Low" in text


def test_the_explanation_names_every_governing_hazard_when_tied():
    text = assess(wind=40, rain=0.30).explanation

    assert "wind 40 mph is High" in text and "rain 0.3 in/h is High" in text


def test_the_explanation_says_when_a_load_rule_raised_the_level():
    risk = assess(wind=47, load=32_000)

    assert risk.level == NT
    assert "wind 47 mph is Severe (45 to 54 mph)" in risk.explanation
    assert "32,000 lb load" in risk.explanation and "over 30,000 lb" in risk.explanation
    assert risk.explanation.count("No Travel") >= 2


# --- Load rules reach the checkpoint -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "wind,load,expected",
    [
        (40, 20_000, H), (40, 30_000, H), (40, 30_001, H), (40, 40_000, H), (40, 40_001, S), (40, 80_000, S),
        (50, 20_000, S), (50, 30_000, S), (50, 30_001, NT), (50, 40_000, NT), (50, 80_000, NT),
        (56, 0, NT), (56, 20_000, NT), (56, 80_000, NT),
        (30, 80_000, M), (34.999, 80_000, M),
    ],
)  # fmt: skip
def test_load_weight_changes_the_checkpoint_level_as_the_rules_say(wind, load, expected):
    assert assess(wind=wind, load=load).level == expected


def test_a_load_rule_records_both_the_weather_level_and_the_raised_level():
    wind = assess(wind=40, load=41_000).hazards[0]

    assert wind.weather_level == H and wind.level == S
    assert wind.load_rule is not None and wind.load_rule.rule_id == "wind_35_44_over_40000_lb"


def test_when_the_weather_alone_is_already_that_high_no_load_rule_is_credited():
    assert assess(wind=60, load=90_000).hazards[0].load_rule is None  # base scale already says No Travel
    assert assess(wind=50, load=0).hazards[0].load_rule is None


def test_load_never_affects_rain_or_snow():
    heavy = assess(rain=0.30, snow=1.5, load=150_000)

    assert [h.level for h in heavy.hazards] == [L, H, H]
    assert all(h.load_rule is None for h in heavy.hazards)


def test_an_empty_truck_is_allowed():
    assert assess(wind=40, load=0).level == H


@pytest.mark.parametrize("load", [-1, math.nan, math.inf])
def test_an_impossible_load_weight_is_rejected(load):
    with pytest.raises(ValueError):
        assess(wind=40, load=load)


# --- No forecast ---------------------------------------------------------------------------------------------------


def test_a_checkpoint_without_a_forecast_is_not_assessed_and_never_low():
    risk = assess_checkpoint(
        checkpoint_id="cp-9",
        distance_from_origin_miles=75,
        reading=None,
        load_weight_lb=30_000,
        unavailable_note="its arrival time is beyond the forecast range",
    )

    assert risk.assessed is False
    assert risk.level is None and risk.hazards == () and risk.governing_hazards == ()
    assert "not assessed" in risk.explanation and "beyond the forecast range" in risk.explanation
