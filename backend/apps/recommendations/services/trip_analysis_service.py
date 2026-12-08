"""Use case: one trip request in, a complete risk analysis and recommendation out.

    plan routes and checkpoints -> forecast at each checkpoint's arrival time -> risk per checkpoint
    -> miles and average risk per route -> recommendation

This service only orchestrates. Routing, weather, risk and ranking each live in their own service and
are tested on their own. A failure in routing or weather propagates (nothing is guessed to fill it).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from django.utils import timezone

from apps.recommendations.domain import Recommendation, RouteCandidate
from apps.recommendations.services.route_assessment import assess_route
from apps.recommendations.services.route_recommendation_service import recommend
from apps.risk.domain import RouteRiskAssessment
from apps.routing.domain import RouteAlternatives, RoutePlan
from apps.weather.domain import CheckpointForecastRequest, CheckpointWeather


class RoutePlanner(Protocol):
    def plan(
        self,
        *,
        origin_query: str,
        destination_query: str,
        departure_time: datetime,
        checkpoint_interval_miles: int,
        now: datetime | None = None,
    ) -> RouteAlternatives: ...


class WeatherProvider(Protocol):
    def get_weather(
        self, requests: Sequence[CheckpointForecastRequest], now: datetime | None = None
    ) -> list[CheckpointWeather]: ...


@dataclass(frozen=True)
class RouteAnalysis:
    plan: RoutePlan
    weather: tuple[CheckpointWeather, ...]  # one per checkpoint, in checkpoint order
    risk: RouteRiskAssessment


@dataclass(frozen=True)
class TripAnalysis:
    alternatives: RouteAlternatives
    load_weight_lb: float
    routes: tuple[RouteAnalysis, ...]
    recommendation: Recommendation


class TripAnalysisService:
    def __init__(self, planner: RoutePlanner, weather: WeatherProvider) -> None:
        self._planner = planner
        self._weather = weather

    def analyze(
        self,
        *,
        origin_query: str,
        destination_query: str,
        departure_time: datetime,
        checkpoint_interval_miles: int,
        load_weight_lb: float,
        now: datetime | None = None,
    ) -> TripAnalysis:
        now = now or timezone.now()  # one clock reading shared by routing and weather
        alternatives = self._planner.plan(
            origin_query=origin_query,
            destination_query=destination_query,
            departure_time=departure_time,
            checkpoint_interval_miles=checkpoint_interval_miles,
            now=now,
        )

        # One weather call for every checkpoint of every route, so locations are batched and shared.
        forecast_requests = [
            CheckpointForecastRequest(cp.checkpoint_id, cp.coordinates, cp.arrival_time)
            for plan in alternatives.plans
            for cp in plan.checkpoints
        ]
        weather_by_id = {w.checkpoint_id: w for w in self._weather.get_weather(forecast_requests, now=now)}

        routes = tuple(self._analyze_route(plan, weather_by_id, load_weight_lb) for plan in alternatives.plans)
        recommendation = recommend([RouteCandidate(r.plan.route_id, r.plan.name, r.risk.summary) for r in routes])
        return TripAnalysis(alternatives, load_weight_lb, routes, recommendation)

    @staticmethod
    def _analyze_route(
        plan: RoutePlan, weather_by_id: dict[str, CheckpointWeather], load_weight_lb: float
    ) -> RouteAnalysis:
        weather = tuple(weather_by_id[cp.checkpoint_id] for cp in plan.checkpoints)
        risk = assess_route(
            route_id=plan.route_id,
            duration_seconds=plan.route.duration_s,
            checkpoints=[(cp.checkpoint_id, cp.distance_from_origin_miles) for cp in plan.checkpoints],
            weather=weather,
            load_weight_lb=load_weight_lb,
        )
        return RouteAnalysis(plan=plan, weather=weather, risk=risk)
