"""The assessment's risk boundaries, one explicit table, checked at two layers.

The expected levels below are written out by hand from the assessment's threshold table (also in
docs/methodology.md), not computed from the code under test. Every value is checked

* directly against the classifier functions, and
* through the real ``POST /api/risk/calculate/`` endpoint (serializer, service, response), so the answer
  a client sees is the one the assessment expects.

Wind is in mph, rain and snow in inches per hour, load in pounds.
"""

import json

import pytest

from apps.risk.domain import RiskLevel
from apps.risk.services.weather_risk_service import classify_rain, classify_snow, classify_wind

URL = "/api/risk/calculate/"

# value -> expected level key. The assessment's edges: the value just inside and on each side of every one.
WIND_MPH = {
    24: "low", 25: "moderate", 34: "moderate", 35: "high",
    44: "high", 45: "severe", 54: "severe", 55: "no_travel",
}  # fmt: skip
RAIN_IN_PER_H = {
    0.09: "low", 0.10: "moderate", 0.24: "moderate", 0.25: "high",
    0.49: "high", 0.50: "severe", 1.00: "severe", 1.01: "no_travel",
}  # fmt: skip
SNOW_IN_PER_H = {
    0.49: "low", 0.50: "moderate", 0.99: "moderate", 1.00: "high",
    1.99: "high", 2.00: "severe", 3.00: "severe", 3.01: "no_travel",
}  # fmt: skip

CLASSIFIERS = {"wind": classify_wind, "rain": classify_rain, "snow": classify_snow}
TABLES = {"wind": WIND_MPH, "rain": RAIN_IN_PER_H, "snow": SNOW_IN_PER_H}
CASES = [(hazard, value, level) for hazard, table in TABLES.items() for value, level in table.items()]


def assess(client, *, wind=0.0, rain=0.0, snow=0.0, load=10_000):
    """One checkpoint through the real endpoint. Returns that checkpoint's assessment."""
    payload = {
        "load_weight_lb": load,
        "routes": [
            {
                "route_id": "route-1",
                "duration_seconds": 3600,
                "checkpoints": [
                    {
                        "checkpoint_id": "cp-1",
                        "distance_from_origin_miles": 25,
                        "wind_mph": wind,
                        "rain_inches_per_hour": rain,
                        "snow_inches_per_hour": snow,
                    }
                ],
            }
        ],
    }
    response = client.post(URL, data=json.dumps(payload), content_type="application/json")
    assert response.status_code == 200, response.content
    return response.json()["routes"][0]["checkpoints"][0]


# --- Weather thresholds ------------------------------------------------------------------------------


@pytest.mark.parametrize(("hazard", "value", "expected"), CASES)
def test_the_classifier_matches_the_assessment_table(hazard, value, expected):
    assert CLASSIFIERS[hazard](value).key == expected


@pytest.mark.parametrize(("hazard", "value", "expected"), CASES)
def test_the_endpoint_reports_the_same_level(client, hazard, value, expected):
    readings = {"wind": 0.0, "rain": 0.0, "snow": 0.0, hazard: value}
    checkpoint = assess(client, **readings)

    hazard_result = next(h for h in checkpoint["hazards"] if h["hazard"] == hazard)
    assert hazard_result["weather_level"]["key"] == expected
    assert hazard_result["level"]["key"] == expected  # a light load never changes a weather level
    assert checkpoint["level"]["key"] == expected  # the other two hazards are calm, so this one decides


def test_every_level_appears_for_every_hazard_so_no_band_is_untested():
    expected = {"low", "moderate", "high", "severe", "no_travel"}
    for table in TABLES.values():
        assert set(table.values()) == expected


def test_the_level_scores_are_one_to_five():
    assert [int(level) for level in RiskLevel] == [1, 2, 3, 4, 5]


# --- Load rules --------------------------------------------------------------------------------------
# (wind mph, load lb) -> level AFTER the load rule. The weather-only level is checked alongside.

LOAD_CASES = [
    # 55 mph or more: No Travel for any load.
    (55, 0, "no_travel"), (55, 10_000, "no_travel"), (55, 30_000, "no_travel"), (55, 40_000, "no_travel"),
    (60, 200_000, "no_travel"),
    # 45 to 54 mph: Severe, and No Travel only when the load is OVER 30,000 lb.
    (45, 30_000, "severe"), (45, 30_001, "no_travel"), (54, 30_000, "severe"), (54, 30_001, "no_travel"),
    (50, 40_000, "no_travel"), (50, 29_999, "severe"),
    # 35 to 44 mph: High, and Severe only when the load is OVER 40,000 lb. 30,000 lb has no effect here.
    (35, 40_000, "high"), (35, 40_001, "severe"), (44, 40_000, "high"), (44, 40_001, "severe"),
    (40, 30_001, "high"), (40, 35_000, "high"), (40, 100_000, "severe"),
    # Below 35 mph no load rule exists, however heavy.
    (34, 200_000, "moderate"), (25, 200_000, "moderate"), (24, 200_000, "low"),
]  # fmt: skip


@pytest.mark.parametrize(("wind", "load", "expected"), LOAD_CASES)
def test_load_rules_match_the_assessment(client, wind, load, expected):
    checkpoint = assess(client, wind=wind, load=load)

    assert checkpoint["level"]["key"] == expected
    wind_result = next(h for h in checkpoint["hazards"] if h["hazard"] == "wind")
    assert wind_result["level"]["key"] == expected
    assert wind_result["weather_level"]["key"] == WIND_MPH_FOR_LOAD_TESTS[wind]


# Weather-only levels for the winds used above (from the same table as WIND_MPH, plus mid-band values).
WIND_MPH_FOR_LOAD_TESTS = {
    24: "low", 25: "moderate", 34: "moderate", 35: "high", 40: "high", 44: "high",
    45: "severe", 50: "severe", 54: "severe", 55: "no_travel", 60: "no_travel",
}  # fmt: skip


@pytest.mark.parametrize(("wind", "load", "rule_id"), [
    (50, 30_001, "wind_45_54_over_30000_lb"),
    (40, 40_001, "wind_35_44_over_40000_lb"),
])  # fmt: skip
def test_a_raised_level_names_the_rule_that_raised_it(client, wind, load, rule_id):
    checkpoint = assess(client, wind=wind, load=load)

    wind_result = next(h for h in checkpoint["hazards"] if h["hazard"] == "wind")
    assert wind_result["load_rule"]["id"] == rule_id


@pytest.mark.parametrize("load", [0, 30_000, 200_000])
def test_at_55_mph_the_weather_alone_is_no_travel_so_no_load_rule_is_reported(client, load):
    # The "any load" rule is the assessment's statement that load does not matter at 55 mph. A rule is only
    # reported when it raises the level, and the wind thresholds already give No Travel.
    wind_result = next(h for h in assess(client, wind=55, load=load)["hazards"] if h["hazard"] == "wind")

    assert wind_result["weather_level"]["key"] == wind_result["level"]["key"] == "no_travel"
    assert wind_result["load_rule"] is None


@pytest.mark.parametrize(("wind", "load"), [(45, 30_000), (35, 40_000), (24, 200_000)])
def test_no_rule_is_reported_when_the_load_is_not_over_the_limit(client, wind, load):
    checkpoint = assess(client, wind=wind, load=load)

    wind_result = next(h for h in checkpoint["hazards"] if h["hazard"] == "wind")
    assert wind_result["load_rule"] is None


@pytest.mark.parametrize("load", [0, 30_001, 40_001, 200_000])
def test_rain_and_snow_ignore_the_load(client, load):
    checkpoint = assess(client, rain=0.30, snow=1.5, load=load)

    by_hazard = {h["hazard"]: h for h in checkpoint["hazards"]}
    assert by_hazard["rain"]["level"]["key"] == "high" and by_hazard["rain"]["load_rule"] is None
    assert by_hazard["snow"]["level"]["key"] == "high" and by_hazard["snow"]["load_rule"] is None


# --- The checkpoint is as bad as its worst hazard ----------------------------------------------------


@pytest.mark.parametrize(
    ("readings", "expected"),
    [
        ({"wind": 24, "rain": 0.09, "snow": 0.49}, "low"),
        ({"wind": 25, "rain": 0.09, "snow": 0.49}, "moderate"),
        ({"wind": 24, "rain": 0.25, "snow": 0.49}, "high"),
        ({"wind": 24, "rain": 0.09, "snow": 2.00}, "severe"),
        ({"wind": 24, "rain": 1.01, "snow": 0.49}, "no_travel"),
        ({"wind": 44, "rain": 0.50, "snow": 0.99}, "severe"),
    ],
)
def test_the_checkpoint_level_is_the_highest_of_its_hazards(client, readings, expected):
    assert assess(client, **readings)["level"]["key"] == expected
