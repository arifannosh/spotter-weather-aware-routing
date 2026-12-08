"""Plain, framework-free data types for routing. Nothing here knows about HTTP or Django."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from apps.core.geo import Coordinates


class EtaMethod(StrEnum):
    """How arrival times were derived. Reported to clients so the precision is never hidden."""

    STEPS = "steps"  # per-step distance/duration (most precise)
    LEGS = "legs"  # per-leg distance/duration
    ROUTE = "route"  # whole-route average speed: used only when no leg/step detail exists
    MIXED = "mixed"  # different legs of one route fell back to different levels


@dataclass(frozen=True)
class GeocodedLocation:
    query: str
    formatted_address: str
    coordinates: Coordinates
    partial_match: bool
    location_type: str | None = None


@dataclass(frozen=True)
class RouteStep:
    path: tuple[Coordinates, ...]
    distance_m: float | None
    static_duration_s: float | None  # Google gives steps no traffic-aware duration


@dataclass(frozen=True)
class RouteLeg:
    path: tuple[Coordinates, ...]
    distance_m: float | None
    duration_s: float | None  # traffic-aware
    static_duration_s: float | None
    steps: tuple[RouteStep, ...]


@dataclass(frozen=True)
class Route:
    """One driving route exactly as the provider described it (no ids, no checkpoints)."""

    labels: tuple[str, ...]
    description: str | None
    distance_m: float
    duration_s: float
    encoded_polyline: str
    path: tuple[Coordinates, ...]
    legs: tuple[RouteLeg, ...]


@dataclass(frozen=True)
class TravelSegment:
    """A stretch of road with known length and travel time, used to place checkpoints and ETAs.

    Within a segment the speed is constant; between segments it can differ.
    """

    distance_m: float
    duration_s: float
    path: tuple[Coordinates, ...]


@dataclass(frozen=True)
class Checkpoint:
    checkpoint_id: str
    route_id: str
    coordinates: Coordinates
    distance_from_origin_miles: float
    distance_to_next_miles: float | None  # None for the final (destination) checkpoint
    arrival_time: datetime


@dataclass(frozen=True)
class RoutePlan:
    route_id: str
    name: str
    route: Route
    eta_method: EtaMethod
    arrival_time: datetime
    checkpoints: tuple[Checkpoint, ...]


@dataclass(frozen=True)
class RouteAlternatives:
    origin: GeocodedLocation
    destination: GeocodedLocation
    departure_time: datetime
    checkpoint_interval_miles: int
    requested_route_count: int
    plans: tuple[RoutePlan, ...]
    notices: tuple[str, ...]
