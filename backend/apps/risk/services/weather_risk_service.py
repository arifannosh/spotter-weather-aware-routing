"""Turns weather values into risk levels, one hazard at a time, then into one checkpoint level.

Thresholds (from the project brief). Ranges are applied to the real, continuous value, so "25-34 mph"
means 25 mph up to but not including 35 mph.

    Level        Wind (mph)    Rain (in/h)        Snow (in/h)
    Low          under 25      under 0.10         under 0.5
    Moderate     25 - 34       0.10 to under 0.25 0.5 to under 1.0
    High         35 - 44       0.25 to under 0.50 1.0 to under 2.0
    Severe       45 - 54       0.50 to 1.00       2.0 to 3.0
    No Travel    55 or more    over 1.00          over 3.0

Note the upper edges: rain of exactly 1.00 in/h is Severe (over 1.00 is No Travel) and snow of exactly
3.0 in/h is Severe (over 3.0 is No Travel).

A checkpoint's risk is the HIGHEST of its three hazard levels. Each hazard's own level is kept so a
reader can see which hazard drove the result.
"""

import math
from dataclasses import dataclass

from apps.risk.domain import CheckpointRisk, Hazard, HazardAssessment, RiskLevel, WeatherReading
from apps.risk.services.load_risk_service import applicable_load_rule, validate_load_weight


@dataclass(frozen=True)
class Band:
    """The lowest value of a level. ``inclusive`` False means the value must be strictly above it."""

    level: RiskLevel
    minimum: float
    inclusive: bool = True


@dataclass(frozen=True)
class HazardScale:
    hazard: Hazard
    name: str
    unit: str
    bands: tuple[Band, ...]  # highest level first
    ranges: dict[RiskLevel, str]  # plain-language range of each level, for explanations


WIND_SCALE = HazardScale(
    hazard=Hazard.WIND,
    name="wind",
    unit="mph",
    bands=(
        Band(RiskLevel.NO_TRAVEL, 55),
        Band(RiskLevel.SEVERE, 45),
        Band(RiskLevel.HIGH, 35),
        Band(RiskLevel.MODERATE, 25),
    ),
    ranges={
        RiskLevel.LOW: "under 25 mph",
        RiskLevel.MODERATE: "25 to 34 mph",
        RiskLevel.HIGH: "35 to 44 mph",
        RiskLevel.SEVERE: "45 to 54 mph",
        RiskLevel.NO_TRAVEL: "55 mph or more",
    },
)

RAIN_SCALE = HazardScale(
    hazard=Hazard.RAIN,
    name="rain",
    unit="in/h",
    bands=(
        Band(RiskLevel.NO_TRAVEL, 1.00, inclusive=False),
        Band(RiskLevel.SEVERE, 0.50),
        Band(RiskLevel.HIGH, 0.25),
        Band(RiskLevel.MODERATE, 0.10),
    ),
    ranges={
        RiskLevel.LOW: "under 0.10 in/h",
        RiskLevel.MODERATE: "0.10 to under 0.25 in/h",
        RiskLevel.HIGH: "0.25 to under 0.50 in/h",
        RiskLevel.SEVERE: "0.50 to 1.00 in/h",
        RiskLevel.NO_TRAVEL: "over 1.00 in/h",
    },
)

SNOW_SCALE = HazardScale(
    hazard=Hazard.SNOW,
    name="snow",
    unit="in/h",
    bands=(
        Band(RiskLevel.NO_TRAVEL, 3.0, inclusive=False),
        Band(RiskLevel.SEVERE, 2.0),
        Band(RiskLevel.HIGH, 1.0),
        Band(RiskLevel.MODERATE, 0.5),
    ),
    ranges={
        RiskLevel.LOW: "under 0.5 in/h",
        RiskLevel.MODERATE: "0.5 to under 1.0 in/h",
        RiskLevel.HIGH: "1.0 to under 2.0 in/h",
        RiskLevel.SEVERE: "2.0 to 3.0 in/h",
        RiskLevel.NO_TRAVEL: "over 3.0 in/h",
    },
)


def classify(value: float, scale: HazardScale) -> RiskLevel:
    """The level of one weather value. Rejects values that cannot be real measurements."""
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{scale.name} must be a finite number, zero or more.")
    for band in scale.bands:
        if value > band.minimum or (band.inclusive and value == band.minimum):
            return band.level
    return RiskLevel.LOW


def classify_wind(wind_mph: float) -> RiskLevel:
    return classify(wind_mph, WIND_SCALE)


def classify_rain(rain_inches_per_hour: float) -> RiskLevel:
    return classify(rain_inches_per_hour, RAIN_SCALE)


def classify_snow(snow_inches_per_hour: float) -> RiskLevel:
    return classify(snow_inches_per_hour, SNOW_SCALE)


def _number(value: float) -> str:
    """Up to three decimals, no trailing zeros (weather values already carry three)."""
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _describe(assessment: HazardAssessment, scale: HazardScale, load_weight_lb: float) -> str:
    text = (
        f"{scale.name} {_number(assessment.value)} {scale.unit} is "
        f"{assessment.weather_level.label} ({scale.ranges[assessment.weather_level]})"
    )
    if assessment.load_rule is not None:
        text += (
            f"; with a {load_weight_lb:,.0f} lb load, {assessment.load_rule.description}, "
            f"so it is {assessment.level.label}"
        )
    return text


def _explain(hazards: tuple[HazardAssessment, ...], level: RiskLevel, load_weight_lb: float) -> str:
    scales = {scale.hazard: scale for scale in (WIND_SCALE, RAIN_SCALE, SNOW_SCALE)}
    if level == RiskLevel.LOW:
        values = ", ".join(f"{scales[h.hazard].name} {_number(h.value)} {scales[h.hazard].unit}" for h in hazards)
        return f"Low risk: {values}. All are below the Moderate thresholds."
    leading = [h for h in hazards if h.level == level]
    others = [h for h in hazards if h.level != level]
    text = f"{level.label} risk: " + "; ".join(_describe(h, scales[h.hazard], load_weight_lb) for h in leading) + "."
    if others:
        text += " Other conditions: " + "; ".join(
            f"{scales[h.hazard].name} {_number(h.value)} {scales[h.hazard].unit} is {h.level.label}" for h in others
        ) + "."
    return text


def assess_checkpoint(
    *,
    checkpoint_id: str,
    distance_from_origin_miles: float,
    reading: WeatherReading | None,
    load_weight_lb: float,
    unavailable_note: str | None = None,
) -> CheckpointRisk:
    """Risk at one checkpoint. ``reading=None`` means no forecast exists: the checkpoint is reported as
    not assessed, never as low risk."""
    validate_load_weight(load_weight_lb)
    if reading is None:
        reason = f" ({unavailable_note})" if unavailable_note else ""
        return CheckpointRisk(
            checkpoint_id=checkpoint_id,
            distance_from_origin_miles=distance_from_origin_miles,
            assessed=False,
            hazards=(),
            level=None,
            governing_hazards=(),
            explanation=f"Risk not assessed: no weather forecast is available for this checkpoint{reason}.",
        )

    hazards: list[HazardAssessment] = []
    for scale, value in (
        (WIND_SCALE, reading.wind_mph),
        (RAIN_SCALE, reading.rain_inches_per_hour),
        (SNOW_SCALE, reading.snow_inches_per_hour),
    ):
        weather_level = classify(value, scale)
        level, rule = weather_level, None
        if scale.hazard == Hazard.WIND:
            candidate = applicable_load_rule(value, load_weight_lb)
            if candidate is not None and candidate.level > weather_level:
                level, rule = candidate.level, candidate
        hazards.append(
            HazardAssessment(
                hazard=scale.hazard, value=value, unit=scale.unit, weather_level=weather_level, level=level, load_rule=rule
            )
        )

    overall = max(h.level for h in hazards)
    return CheckpointRisk(
        checkpoint_id=checkpoint_id,
        distance_from_origin_miles=distance_from_origin_miles,
        assessed=True,
        hazards=tuple(hazards),
        level=overall,
        governing_hazards=tuple(h.hazard for h in hazards if h.level == overall),
        explanation=_explain(tuple(hazards), overall, load_weight_lb),
    )
