"""Plain, framework-free data types for route recommendations."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from apps.core.geo import Coordinates
from apps.risk.domain import RouteRiskSummary


class RouteStatus(StrEnum):
    RECOMMENDED = "recommended"  # the best route that has no No Travel stretch
    ALTERNATIVE = "alternative"  # usable, but ranked below the recommended route
    UNSAFE = "unsafe"  # has at least one stretch rated No Travel; never recommended
    NOT_ASSESSED = "not_assessed"  # no weather forecast along the whole route; cannot be judged


class RecommendationStatus(StrEnum):
    RECOMMENDED = "recommended"
    NO_SAFE_ROUTE = "no_safe_route"  # every route has a No Travel stretch
    WEATHER_UNAVAILABLE = "weather_unavailable"  # nothing could be recommended because weather is missing


@dataclass(frozen=True)
class RouteCandidate:
    route_id: str
    name: str
    summary: RouteRiskSummary


@dataclass(frozen=True)
class RouteVerdict:
    route_id: str
    status: RouteStatus
    rank: int | None  # 1 = recommended; None for routes that are not eligible
    reason: str


@dataclass(frozen=True)
class Recommendation:
    status: RecommendationStatus
    recommended_route_id: str | None
    message: str
    deciding_factor: str | None
    caveats: tuple[str, ...]
    verdicts: tuple[RouteVerdict, ...]  # same order as the routes that were passed in


@dataclass(frozen=True)
class TimelineCheckpoint:
    """A checkpoint as the forecast timeline needs it: where it is, how far along, and when the truck is due."""

    checkpoint_id: str
    coordinates: Coordinates
    distance_from_origin_miles: float
    arrival_time: datetime  # timezone-aware; for the departure time the trip was first analysed with


@dataclass(frozen=True)
class TimelineRoute:
    route_id: str
    name: str
    duration_seconds: float
    arrival_time: datetime  # at the destination, for the original departure time
    checkpoints: tuple[TimelineCheckpoint, ...]  # in route order
