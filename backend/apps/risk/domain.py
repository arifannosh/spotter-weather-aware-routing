"""Plain, framework-free data types for weather risk. Nothing here knows about HTTP or Django."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum, StrEnum


class RiskLevel(IntEnum):
    """Ordered risk levels. The integer value is the documented ordinal score used for averaging."""

    LOW = 1
    MODERATE = 2
    HIGH = 3
    SEVERE = 4
    NO_TRAVEL = 5

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()  # NO_TRAVEL -> "No Travel"

    @property
    def key(self) -> str:
        return self.name.lower()  # NO_TRAVEL -> "no_travel"


class Hazard(StrEnum):
    WIND = "wind"
    RAIN = "rain"
    SNOW = "snow"


@dataclass(frozen=True)
class WeatherReading:
    """Weather at one checkpoint in the units the thresholds use."""

    wind_mph: float
    rain_inches_per_hour: float
    snow_inches_per_hour: float


@dataclass(frozen=True)
class CheckpointRiskInput:
    """What the risk rules need to know about one checkpoint."""

    checkpoint_id: str
    distance_from_origin_miles: float
    reading: WeatherReading | None  # None = no forecast available
    unavailable_note: str | None = None  # plain-language reason, shown in the explanation


@dataclass(frozen=True)
class RouteRiskInput:
    route_id: str
    duration_seconds: float
    checkpoints: tuple[CheckpointRiskInput, ...]  # in route order


@dataclass(frozen=True)
class LoadRule:
    """A rule that raises wind risk for a heavy load. It can only raise a level, never lower it."""

    rule_id: str
    wind_min_mph: float  # inclusive
    wind_max_mph: float | None  # exclusive; None means no upper limit
    heavier_than_lb: float | None  # exclusive; None means any load
    level: RiskLevel
    description: str


@dataclass(frozen=True)
class HazardAssessment:
    """The classification of one hazard at one checkpoint, kept separate from the others."""

    hazard: Hazard
    value: float
    unit: str
    weather_level: RiskLevel  # from the weather thresholds alone
    level: RiskLevel  # after load rules; never lower than weather_level
    load_rule: LoadRule | None  # set only when a load rule raised the level


@dataclass(frozen=True)
class CheckpointRisk:
    checkpoint_id: str
    distance_from_origin_miles: float
    assessed: bool  # False when no weather forecast exists for the checkpoint
    hazards: tuple[HazardAssessment, ...]  # empty when not assessed
    level: RiskLevel | None  # the highest hazard level; None when not assessed
    governing_hazards: tuple[Hazard, ...]  # the hazard(s) at that highest level
    explanation: str
    # The stretch of road this checkpoint stands for. Filled in by route aggregation.
    represented_from_miles: float | None = None
    represented_to_miles: float | None = None


@dataclass(frozen=True)
class RouteRiskSummary:
    route_id: str
    total_distance_miles: float
    duration_seconds: float
    miles_by_level: Mapping[RiskLevel, float]  # every level is present, 0.0 when none
    unknown_miles: float  # stretches whose checkpoint has no forecast; never counted as any level
    assessed_miles: float
    average_risk: float | None  # distance-weighted mean of the ordinal scores; None if nothing assessed
    highest_level: RiskLevel | None  # highest level at any checkpoint

    @property
    def weather_complete(self) -> bool:
        return self.unknown_miles == 0

    @property
    def has_no_travel(self) -> bool:
        return self.highest_level == RiskLevel.NO_TRAVEL


@dataclass(frozen=True)
class RouteRiskAssessment:
    summary: RouteRiskSummary
    checkpoints: tuple[CheckpointRisk, ...]
