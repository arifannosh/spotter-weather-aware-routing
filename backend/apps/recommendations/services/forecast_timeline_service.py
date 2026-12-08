"""The same trip, leaving 0 to 48 hours later: weather, risk and recommendation at each departure.

Moving the departure by ``h`` hours moves every checkpoint's arrival by ``h`` hours, so each checkpoint
meets a different hour of the forecast. For every shift the service re-reads the forecast at the shifted
arrival time, re-applies the risk rules and re-ranks the routes, using exactly the code the original
analysis used (``assess_route`` and ``recommend``).

What is NOT recomputed: the routes, their distances and their travel times. Google is not called again,
so the travel time of a shifted departure is the travel time of the original one. Traffic-aware
durations can differ at another hour; that difference is not modelled, and the API says so.

One forecast request covers every checkpoint at every shift: the weather service fetches one hourly
series per ~1 km grid cell (and reuses its cache), so the 49 shifts cost no more upstream calls than one.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from apps.recommendations.domain import Recommendation, RouteCandidate, TimelineRoute
from apps.recommendations.services.route_assessment import assess_route
from apps.recommendations.services.route_recommendation_service import recommend
from apps.risk.domain import RouteRiskAssessment
from apps.weather.domain import CheckpointForecastRequest, CheckpointWeather

MAX_OFFSET_HOURS = 48


class WeatherProvider(Protocol):
    def get_weather(
        self, requests: Sequence[CheckpointForecastRequest], now: datetime | None = None
    ) -> list[CheckpointWeather]: ...


@dataclass(frozen=True)
class ShiftedRoute:
    route: TimelineRoute  # exactly as supplied: original distances, durations and arrival times
    arrival_time: datetime  # at the destination, after the shift
    weather: tuple[CheckpointWeather, ...]  # per checkpoint; ``arrival_time`` is the shifted one
    risk: RouteRiskAssessment


@dataclass(frozen=True)
class ForecastStep:
    offset_hours: int
    routes: tuple[ShiftedRoute, ...]
    recommendation: Recommendation


@dataclass(frozen=True)
class ForecastTimeline:
    load_weight_lb: float
    steps: tuple[ForecastStep, ...]  # offset 0 first, then 1, 2, ... up to the maximum


class ForecastTimelineService:
    def __init__(self, weather: WeatherProvider) -> None:
        self._weather = weather

    def build(
        self,
        routes: Sequence[TimelineRoute],
        load_weight_lb: float,
        max_offset_hours: int = MAX_OFFSET_HOURS,
        now: datetime | None = None,
    ) -> ForecastTimeline:
        """Raises ``ApplicationError`` subclasses if the forecast provider fails; never guesses values."""
        if not 0 <= max_offset_hours <= MAX_OFFSET_HOURS:
            raise ValueError(f"max_offset_hours must be between 0 and {MAX_OFFSET_HOURS}.")
        offsets = range(max_offset_hours + 1)

        # One request per checkpoint per shift, in a fixed order that is read back below.
        requests = [
            CheckpointForecastRequest(
                f"{cp.checkpoint_id}@+{offset}h", cp.coordinates, cp.arrival_time + timedelta(hours=offset)
            )
            for offset in offsets
            for route in routes
            for cp in route.checkpoints
        ]
        results = self._weather.get_weather(requests, now=now)
        if len(results) != len(requests):
            raise ValueError(f"The weather provider returned {len(results)} results for {len(requests)} requests.")

        steps = []
        cursor = 0
        for offset in offsets:
            shifted_routes = []
            for route in routes:
                weather = tuple(results[cursor : cursor + len(route.checkpoints)])
                cursor += len(route.checkpoints)
                risk = assess_route(
                    route_id=route.route_id,
                    duration_seconds=route.duration_seconds,
                    checkpoints=[(cp.checkpoint_id, cp.distance_from_origin_miles) for cp in route.checkpoints],
                    weather=weather,
                    load_weight_lb=load_weight_lb,
                )
                shifted_routes.append(
                    ShiftedRoute(route, route.arrival_time + timedelta(hours=offset), weather, risk)
                )
            recommendation = recommend([RouteCandidate(r.route.route_id, r.route.name, r.risk.summary) for r in shifted_routes])
            steps.append(ForecastStep(offset, tuple(shifted_routes), recommendation))
        return ForecastTimeline(load_weight_lb, tuple(steps))
