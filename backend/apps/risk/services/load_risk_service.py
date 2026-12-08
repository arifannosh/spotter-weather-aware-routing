"""Load-weight rules for wind risk.

A heavy or tall load is affected by wind sooner. These rules are applied IN ADDITION to the plain wind
thresholds: they can raise a wind level, never lower it.

Wind ranges are written the way the brief writes them ("35-44 mph", "45-54 mph") and applied to the
real, continuous wind value: 35 mph up to but not including 45 mph, and so on. The weight comparisons
are strict: a load of exactly 30,000 lb is NOT "over 30,000 lb".
"""

import math

from apps.risk.domain import LoadRule, RiskLevel

LOAD_RULES: tuple[LoadRule, ...] = (
    LoadRule(
        rule_id="wind_55_plus_any_load",
        wind_min_mph=55,
        wind_max_mph=None,
        heavier_than_lb=None,
        level=RiskLevel.NO_TRAVEL,
        description="wind of 55 mph or more is No Travel for any load",
    ),
    LoadRule(
        rule_id="wind_45_54_over_30000_lb",
        wind_min_mph=45,
        wind_max_mph=55,
        heavier_than_lb=30_000,
        level=RiskLevel.NO_TRAVEL,
        description="wind of 45 to 54 mph is No Travel for a load over 30,000 lb",
    ),
    LoadRule(
        rule_id="wind_35_44_over_40000_lb",
        wind_min_mph=35,
        wind_max_mph=45,
        heavier_than_lb=40_000,
        level=RiskLevel.SEVERE,
        description="wind of 35 to 44 mph is Severe for a load over 40,000 lb",
    ),
)


def validate_load_weight(load_weight_lb: float) -> float:
    if not math.isfinite(load_weight_lb) or load_weight_lb < 0:
        raise ValueError("Load weight must be a finite number of pounds, zero or more.")
    return load_weight_lb


def applicable_load_rule(wind_mph: float, load_weight_lb: float) -> LoadRule | None:
    """The matching rule with the highest resulting level, or ``None`` if no rule applies."""
    validate_load_weight(load_weight_lb)
    matching = [
        rule
        for rule in LOAD_RULES
        if wind_mph >= rule.wind_min_mph
        and (rule.wind_max_mph is None or wind_mph < rule.wind_max_mph)
        and (rule.heavier_than_lb is None or load_weight_lb > rule.heavier_than_lb)
    ]
    # max() keeps the first of equal levels, so the order of LOAD_RULES decides ties.
    return max(matching, key=lambda rule: rule.level, default=None)
