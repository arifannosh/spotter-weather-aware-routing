"""Use case: origin + destination + departure -> up to three routes, each with checkpoints.

Coordinates the geocoder, the routes provider and checkpoint generation. It adds no data of its
own: if the provider returns fewer than three routes, fewer are returned and a notice says so.
"""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Protocol

from django.utils import timezone

from apps.core.geo import Coordinates, haversine_m
from apps.routing.domain import (
    GeocodedLocation,
    Route,
    RouteAlternatives,
    RoutePlan,
)
from apps.routing.errors import SameLocationError
from apps.routing.services.checkpoint_service import build_segments, generate_checkpoints

logger = logging.getLogger(__name__)

MAX_ROUTES = 3

# The provider rejects a departure time that is not in the future for driving requests, so a
# departure this close to "now" is sent as "depart now" (no departureTime) instead.
MIN_FUTURE_DEPARTURE = timedelta(minutes=2)

# Origin and destination closer than this are treated as the same place.
SAME_LOCATION_THRESHOLD_M = 100.0


class Geocoder(Protocol):
    def geocode(self, query: str, *, field: str = ...) -> GeocodedLocation: ...


class RoutesProvider(Protocol):
    def compute_routes(
        self,
        origin: Coordinates,
        destination: Coordinates,
        departure_time: datetime | None,
    ) -> list[Route]: ...


def _distinct_routes(routes: list[Route]) -> tuple[list[Route], int]:
    """Drop routes whose geometry is identical to an earlier one. Returns (kept, dropped_count)."""
    seen: set[str] = set()
    kept: list[Route] = []
    for route in routes:
        if route.encoded_polyline in seen:
            continue
        seen.add(route.encoded_polyline)
        kept.append(route)
    return kept, len(routes) - len(kept)


class RoutePlannerService:
    def __init__(
        self,
        geocoder: Geocoder,
        routes_provider: RoutesProvider,
        provider_notices: Sequence[str] = (),
    ) -> None:
        self._geocoder = geocoder
        self._routes_provider = routes_provider
        # Limits of the chosen provider (for example "no live traffic"), shown with every result.
        self._provider_notices = tuple(provider_notices)

    def plan(
        self,
        *,
        origin_query: str,
        destination_query: str,
        departure_time: datetime,
        checkpoint_interval_miles: int,
        now: datetime | None = None,
    ) -> RouteAlternatives:
        now = now or timezone.now()
        # A departure that has already passed means "leave now"; arrival times are based on that.
        effective_departure = max(departure_time, now)

        origin = self._geocoder.geocode(origin_query, field="origin")
        destination = self._geocoder.geocode(destination_query, field="destination")
        if haversine_m(origin.coordinates, destination.coordinates) < SAME_LOCATION_THRESHOLD_M:
            raise SameLocationError()

        provider_departure = effective_departure if departure_time > now + MIN_FUTURE_DEPARTURE else None
        routes = self._routes_provider.compute_routes(origin.coordinates, destination.coordinates, provider_departure)

        distinct, duplicate_count = _distinct_routes(routes)
        selected = distinct[:MAX_ROUTES]
        notices = self._notices(selected_count=len(selected), available_count=len(distinct), duplicates=duplicate_count)
        notices.extend(self._provider_notices)

        plans = tuple(
            self._plan_route(index, route, effective_departure, checkpoint_interval_miles)
            for index, route in enumerate(selected, start=1)
        )
        return RouteAlternatives(
            origin=origin,
            destination=destination,
            departure_time=effective_departure,
            checkpoint_interval_miles=checkpoint_interval_miles,
            requested_route_count=MAX_ROUTES,
            plans=plans,
            notices=tuple(notices),
        )

    @staticmethod
    def _plan_route(index: int, route: Route, departure: datetime, interval_miles: int) -> RoutePlan:
        route_id = f"route-{index}"
        segments, eta_method = build_segments(route)
        checkpoints = generate_checkpoints(
            route_id=route_id,
            segments=segments,
            departure_time=departure,
            interval_miles=interval_miles,
        )
        return RoutePlan(
            route_id=route_id,
            name=f"Route {index}",
            route=route,
            eta_method=eta_method,
            arrival_time=checkpoints[-1].arrival_time,
            checkpoints=checkpoints,
        )

    @staticmethod
    def _notices(*, selected_count: int, available_count: int, duplicates: int) -> list[str]:
        notices: list[str] = []
        if duplicates:
            notices.append(f"{duplicates} duplicate route(s) with identical geometry were removed.")
        if selected_count < MAX_ROUTES:
            notices.append(
                f"The routing provider returned {selected_count} distinct route option(s) for this trip "
                f"(up to {MAX_ROUTES} are requested). No additional routes were generated."
            )
        if available_count > MAX_ROUTES:
            notices.append(f"The provider offered {available_count} routes; the first {MAX_ROUTES} are shown.")
        return notices
