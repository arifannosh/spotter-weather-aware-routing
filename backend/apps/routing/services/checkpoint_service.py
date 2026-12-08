"""Weather checkpoint generation and arrival-time estimation. Pure logic: no I/O, no Django.

Method
------
1. ``build_segments`` turns a route into a list of ``TravelSegment`` (length, travel time, path)
   using the most detailed data the provider gave, in this order:

   * steps  - each step's own distance and duration. Google gives steps only a *static*
              (traffic-free) duration, so each leg's step durations are scaled by
              ``leg.duration / sum(step.static_duration)`` to include expected traffic.
   * legs   - each leg's distance and traffic-aware duration.
   * route  - one segment for the whole route (constant average speed). Used only when no
              leg or step detail is usable, and reported as such to clients.

2. ``generate_checkpoints`` walks that timeline. A checkpoint at distance ``d`` sits at fraction
   ``(d - segment_start) / segment_length`` along the segment's path, and its elapsed time is
   interpolated within the same segment. Speed is therefore constant only *within* a segment.
"""

import logging
from bisect import bisect_right
from collections.abc import Sequence
from datetime import datetime, timedelta

from apps.core.geo import Coordinates, meters_to_miles, miles_to_meters
from apps.routing.domain import (
    Checkpoint,
    EtaMethod,
    Route,
    RouteLeg,
    TravelSegment,
)
from apps.routing.geometry import path_length_m, point_along_path

logger = logging.getLogger(__name__)

# Two checkpoints closer than this are the same place. Prevents a duplicate when the route
# length is (almost exactly) a multiple of the interval, e.g. 300.000 mi with a 25 mi interval.
DUPLICATE_TOLERANCE_MILES = 0.01

# If leg/step distances disagree with the route's total by more than this, the detail is
# incomplete or inconsistent, so the route-level fallback is used instead of trusting it.
MAX_DETAIL_DISTANCE_MISMATCH = 0.05

_DISTANCE_DECIMALS = 3


def _steps_to_segments(leg: RouteLeg) -> list[TravelSegment] | None:
    """Per-step segments scaled to the leg's traffic-aware duration, or None if unusable."""
    if not leg.steps:
        return None
    for step in leg.steps:
        if len(step.path) < 2 or step.static_duration_s is None:
            return None

    static_total = sum(step.static_duration_s or 0.0 for step in leg.steps)
    scale = 1.0
    if leg.duration_s is not None and static_total > 0:
        scale = leg.duration_s / static_total

    return [
        TravelSegment(
            distance_m=step.distance_m if step.distance_m is not None else path_length_m(step.path),
            duration_s=(step.static_duration_s or 0.0) * scale,
            path=step.path,
        )
        for step in leg.steps
    ]


def _leg_to_segment(leg: RouteLeg) -> list[TravelSegment] | None:
    duration = leg.duration_s if leg.duration_s is not None else leg.static_duration_s
    if len(leg.path) < 2 or duration is None:
        return None
    distance = leg.distance_m if leg.distance_m is not None else path_length_m(leg.path)
    return [TravelSegment(distance_m=distance, duration_s=duration, path=leg.path)]


def _route_to_segment(route: Route) -> list[TravelSegment]:
    return [TravelSegment(distance_m=route.distance_m, duration_s=route.duration_s, path=route.path)]


def build_segments(route: Route) -> tuple[tuple[TravelSegment, ...], EtaMethod]:
    """Choose the most detailed trustworthy timeline for ``route`` and report which was used."""
    segments: list[TravelSegment] = []
    methods: set[EtaMethod] = set()

    for leg in route.legs:
        leg_segments = _steps_to_segments(leg)
        method = EtaMethod.STEPS
        if leg_segments is None:
            leg_segments = _leg_to_segment(leg)
            method = EtaMethod.LEGS
        if leg_segments is None:
            segments = []
            break
        segments.extend(leg_segments)
        methods.add(method)

    if segments:
        detail_distance = sum(segment.distance_m for segment in segments)
        mismatch = abs(detail_distance - route.distance_m) / route.distance_m if route.distance_m else 0.0
        if mismatch <= MAX_DETAIL_DISTANCE_MISMATCH:
            method = methods.pop() if len(methods) == 1 else EtaMethod.MIXED
            return tuple(segments), method
        logger.warning(
            "Leg/step distances differ from the route total by %.1f%%; using route-level timing.",
            mismatch * 100,
        )

    logger.warning("No usable leg/step detail; estimating arrival times at constant average speed.")
    return tuple(_route_to_segment(route)), EtaMethod.ROUTE


class _Timeline:
    """Cumulative distance/time lookup over an ordered list of segments."""

    def __init__(self, segments: Sequence[TravelSegment]) -> None:
        if not segments:
            raise ValueError("A timeline needs at least one segment.")
        self._segments = list(segments)
        self._start_distance_m: list[float] = []
        self._start_elapsed_s: list[float] = []
        distance = 0.0
        elapsed = 0.0
        for segment in self._segments:
            self._start_distance_m.append(distance)
            self._start_elapsed_s.append(elapsed)
            distance += segment.distance_m
            elapsed += segment.duration_s
        self.total_distance_m = distance
        self.total_duration_s = elapsed

    def end(self) -> tuple[Coordinates, float]:
        for segment in reversed(self._segments):
            if segment.path:
                return segment.path[-1], self.total_duration_s
        raise ValueError("Timeline has no geometry.")

    def locate(self, distance_m: float) -> tuple[Coordinates, float]:
        """Position and elapsed seconds after driving ``distance_m`` from the origin."""
        if distance_m >= self.total_distance_m:
            return self.end()
        # Last segment starting at or before this distance. A boundary belongs to the next
        # segment, which also skips zero-length (time-only) segments correctly.
        index = max(bisect_right(self._start_distance_m, distance_m) - 1, 0)
        segment = self._segments[index]
        if segment.distance_m <= 0:
            return self.end()
        fraction = (distance_m - self._start_distance_m[index]) / segment.distance_m
        position = point_along_path(segment.path, fraction)
        return position, self._start_elapsed_s[index] + fraction * segment.duration_s


def generate_checkpoints(
    *,
    route_id: str,
    segments: Sequence[TravelSegment],
    departure_time: datetime,
    interval_miles: int,
) -> tuple[Checkpoint, ...]:
    """Checkpoints every ``interval_miles`` from the origin, ending with the destination.

    The origin itself is not a checkpoint. The destination is always the last checkpoint and is
    never duplicated, even when the route length is an exact multiple of the interval.
    """
    if interval_miles <= 0:
        raise ValueError("The checkpoint interval must be positive.")
    if departure_time.tzinfo is None:
        raise ValueError("departure_time must be timezone-aware.")

    timeline = _Timeline(segments)
    total_miles = meters_to_miles(timeline.total_distance_m)

    distances_miles: list[float] = []
    multiple = 1
    while multiple * interval_miles < total_miles - DUPLICATE_TOLERANCE_MILES:
        distances_miles.append(float(multiple * interval_miles))
        multiple += 1
    distances_miles.append(total_miles)

    located: list[tuple[float, Coordinates, float]] = []
    for miles in distances_miles:
        is_destination = miles == total_miles
        position, elapsed = timeline.end() if is_destination else timeline.locate(miles_to_meters(miles))
        located.append((round(miles, _DISTANCE_DECIMALS), position, elapsed))

    checkpoints: list[Checkpoint] = []
    for index, (miles, position, elapsed) in enumerate(located):
        next_miles = located[index + 1][0] if index + 1 < len(located) else None
        checkpoints.append(
            Checkpoint(
                checkpoint_id=f"{route_id}-cp-{index + 1}",
                route_id=route_id,
                coordinates=position,
                distance_from_origin_miles=miles,
                distance_to_next_miles=(
                    round(next_miles - miles, _DISTANCE_DECIMALS) if next_miles is not None else None
                ),
                arrival_time=departure_time + timedelta(seconds=round(elapsed)),
            )
        )
    return tuple(checkpoints)
