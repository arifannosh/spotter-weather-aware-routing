"""OpenRouteService (ORS) integration: an optional, free-tier provider for routing and geocoding.

Google stays the default provider. This one exists so the app can be tried end to end with a free
key. It is selected with ``ROUTING_PROVIDER=openrouteservice``.

What differs from Google, and how the app stays honest about it:

* **No traffic.** ORS durations are static road-speed estimates. ``departure_time`` is accepted so
  both providers share one interface, but it is ignored. The planner adds a notice saying so.
* **Alternatives only on short trips.** The hosted service refuses alternative routes beyond about
  100 km (error code 2004). Trips that are clearly short ask for three routes; everything else asks
  for one, and a refusal is retried once without alternatives. A single route is returned as a single
  route. Nothing is invented.
* **Trucks.** The ``driving-hgv`` profile is used with no weight, height or length restrictions,
  because the app does not collect vehicle dimensions. It is truck-appropriate roads, not a
  permit-checked truck route.

Host and authentication (checked with real, key-less requests; the authenticated response shapes are
described by ORS's documentation and tested here against that, not against live answers):

* The old ``api.openrouteservice.org`` host is retired (HTTP 410). The current host is
  ``api.heigit.org``.
* The key is sent as the raw ``Authorization`` header, never in the URL, so it cannot reach access
  logs. Every call goes through ``UpstreamClient``, which never logs URLs or exception text.
"""

import logging
from datetime import datetime
from typing import Any

import httpx

from apps.core.exceptions import ExternalServiceError, ServiceNotConfiguredError
from apps.core.geo import Coordinates, haversine_m
from apps.core.upstream import UpstreamClient
from apps.routing.domain import GeocodedLocation, Route, RouteLeg, RouteStep
from apps.routing.errors import LocationNotFoundError, RouteNotFoundError
from apps.routing.geometry import decode_polyline, path_length_m

logger = logging.getLogger(__name__)

PROVIDER_NAME = "OpenRouteService"
BASE_URL = "https://api.heigit.org"
DIRECTIONS_URL = f"{BASE_URL}/openrouteservice/v2/directions/driving-hgv/json"
GEOCODING_URL = f"{BASE_URL}/pelias/v1/search"

NOT_CONFIGURED_MESSAGE = "OpenRouteService is not configured on the server. Set OPENROUTESERVICE_API_KEY."

# ORS error codes (documented): 2004 = a request limit was exceeded, 2009 = no route found,
# 2010 = a coordinate could not be matched to a road.
CODE_LIMIT_EXCEEDED = 2004
CODES_NO_ROUTE = frozenset({2009, 2010})

# The hosted limit for alternative routes is about 100 km of *route* distance, which is longer than the
# straight line. Asking only when the straight line is well under that avoids most refusals; the rest are
# retried without alternatives.
ALTERNATIVES_MAX_STRAIGHT_LINE_M = 70_000.0
REQUESTED_ALTERNATIVES = 3

# Measured live: a request for three alternatives takes 9 to 10 seconds, against about 0.2 seconds for one
# route, which is more than the usual 10 second limit. Only that request gets this longer limit (or the
# configured one, if that is larger); everything else keeps UPSTREAM_TIMEOUT_SECONDS.
ALTERNATIVES_TIMEOUT_SECONDS = 30.0

# If the step geometry does not add up to the step distances within this fraction, the step boundaries
# cannot be trusted and the leg-level timeline is used instead.
MAX_STEP_GEOMETRY_MISMATCH = 0.05

# ORS names unnamed roads with this placeholder.
_UNNAMED_ROAD = "-"


def _require_key(api_key: str) -> str:
    if not api_key:
        raise ServiceNotConfiguredError(NOT_CONFIGURED_MESSAGE)
    return api_key


def _error_code(response: httpx.Response) -> int | None:
    """The ``error.code`` of an ORS error body, or None when the body has no such number."""
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, int) and not isinstance(code, bool) else None


def _raise_for_rejection(response: httpx.Response) -> None:
    """Turn an ORS 4xx answer into a safe application error. Only the status and code are logged.

    The upstream message is never logged or returned: for routing errors it can contain the
    coordinates the user asked about.
    """
    status_code = response.status_code
    logger.error("%s rejected the request with HTTP %s (error code %s).", PROVIDER_NAME, status_code, _error_code(response))
    if status_code in (401, 403):
        # 401: no key. 403: the key is wrong or its daily quota is used up (ORS answers both with 403).
        raise ExternalServiceError(f"{PROVIDER_NAME} did not accept the server's key or quota.")
    raise ExternalServiceError(f"{PROVIDER_NAME} rejected the request.")


class OpenRouteServiceGeocodingService:
    """Free-text address -> coordinates, using ORS's Pelias-based geocoder."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = _require_key(api_key)
        self._http = UpstreamClient(PROVIDER_NAME, timeout_seconds=timeout_seconds, client=client)

    def geocode(self, query: str, *, field: str = "location") -> GeocodedLocation:
        """Resolve one address. ``field`` ("origin"/"destination") only labels error messages."""
        response = self._http.request(
            "GET",
            GEOCODING_URL,
            params={"text": query, "size": 1},
            headers={"Authorization": self._api_key},
            raise_for_client_error=False,
        )
        if response.status_code >= 400:
            _raise_for_rejection(response)

        body = self._http.parse_json(response)
        features = body.get("features") if isinstance(body, dict) else None
        if not isinstance(features, list):
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable response.")
        if not features:
            raise LocationNotFoundError(f"No location could be found for the {field} you entered.")
        return self._parse_feature(query, features[0])

    @staticmethod
    def _parse_feature(query: str, feature: Any) -> GeocodedLocation:
        try:
            longitude, latitude = feature["geometry"]["coordinates"][:2]
            properties = feature["properties"]
            return GeocodedLocation(
                query=query,
                formatted_address=str(properties["label"]),
                coordinates=Coordinates(float(latitude), float(longitude)),
                # Pelias says "fallback" when it could only match a coarser place than was typed.
                partial_match=properties.get("match_type") == "fallback",
                location_type=None,  # Pelias has no equivalent of Google's location type
            )
        except (KeyError, IndexError, TypeError, ValueError):
            logger.error("%s returned a result that could not be parsed.", PROVIDER_NAME)
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable response.") from None


# --- Directions parsing ----------------------------------------------------------------------------


def _number(value: Any) -> float:
    """A finite, non-negative number. Raises ``ValueError`` for anything else."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("Expected a number.")
    number = float(value)
    if not 0.0 <= number < float("inf"):
        raise ValueError("Expected a finite, non-negative number.")
    return number


def _way_point_range(raw_step: dict[str, Any], point_count: int) -> tuple[int, int]:
    """The inclusive ``(first, last)`` indexes of a step in the route geometry. Raises if invalid."""
    first, last = raw_step["way_points"]
    for index in (first, last):
        if isinstance(index, bool) or not isinstance(index, int):
            raise ValueError("Way point index is not an integer.")
    if not 0 <= first <= last < point_count:
        raise ValueError("Way point range is outside the route geometry.")
    return first, last


def _parse_steps(
    raw_steps: Any, route_path: tuple[Coordinates, ...]
) -> tuple[tuple[RouteStep, ...], tuple[int, int] | None]:
    """Return the usable steps of one segment and the span of geometry it covers.

    Steps are ``(RouteStep, ...)`` with their own slice of the route geometry. A step that covers a
    single point and has no length or time (ORS's final "arrive" step) is dropped. If any step is
    malformed, or the steps' geometry contradicts their distances, no steps are returned at all, so the
    planner falls back to the leg's own distance and duration instead of mixing good and bad data.
    The span is ``None`` when it cannot be determined.
    """
    if not isinstance(raw_steps, list) or not raw_steps:
        return (), None

    steps: list[RouteStep] = []
    first_index: int | None = None
    last_index = 0
    try:
        for raw in raw_steps:
            first, last = _way_point_range(raw, len(route_path))
            distance_m = _number(raw["distance"])
            duration_s = _number(raw["duration"])
            first_index = first if first_index is None else first_index
            last_index = last
            if first == last:
                if distance_m == 0.0 and duration_s == 0.0:
                    continue  # the final "arrive" step
                raise ValueError("A step with length covers a single geometry point.")
            steps.append(
                RouteStep(path=route_path[first : last + 1], distance_m=distance_m, static_duration_s=duration_s)
            )
    except (KeyError, TypeError, ValueError):
        return (), None
    if first_index is None:
        return (), None

    span = (first_index, last_index)
    stated = sum(step.distance_m or 0.0 for step in steps)
    drawn = sum(path_length_m(step.path) for step in steps)
    if stated > 0 and abs(drawn - stated) / stated > MAX_STEP_GEOMETRY_MISMATCH:
        logger.warning("%s step geometry does not match the step distances; using leg-level timing.", PROVIDER_NAME)
        return (), span
    return tuple(steps), span


def _parse_segment(raw: dict[str, Any], route_path: tuple[Coordinates, ...], *, only_segment: bool) -> RouteLeg:
    distance_m = _number(raw["distance"])
    duration_s = _number(raw["duration"])
    steps, span = _parse_steps(raw.get("steps"), route_path)
    if span is not None:
        leg_path = route_path[span[0] : span[1] + 1]
    elif only_segment:
        leg_path = route_path  # one segment (two waypoints) always covers the whole route
    else:
        leg_path = ()
    # ORS has no traffic model, so the duration is its own static estimate.
    return RouteLeg(
        path=leg_path,
        distance_m=distance_m,
        duration_s=duration_s,
        static_duration_s=duration_s,
        steps=steps,
    )


def _describe(raw_segments: Any) -> str | None:
    """"via <road>" for the road the route spends the most distance on, if any road has a name."""
    totals: dict[str, float] = {}
    for step in _iter_steps(raw_segments):
        name, distance = step.get("name"), step.get("distance")
        if not isinstance(name, str) or name.strip() in ("", _UNNAMED_ROAD):
            continue
        if isinstance(distance, int | float) and not isinstance(distance, bool):
            totals[name.strip()] = totals.get(name.strip(), 0.0) + float(distance)
    if not totals:
        return None
    return f"via {max(totals, key=lambda name: totals[name])}"


def _iter_steps(raw_segments: Any):
    """Every dict-shaped step of every segment. The description is cosmetic, so odd shapes are skipped."""
    if not isinstance(raw_segments, list):
        return
    for segment in raw_segments:
        steps = segment.get("steps") if isinstance(segment, dict) else None
        if isinstance(steps, list):
            yield from (step for step in steps if isinstance(step, dict))


def parse_route(raw: dict[str, Any]) -> Route:
    """Convert one entry of the response's ``routes`` array. Raises on missing required fields."""
    encoded = raw["geometry"]
    if not isinstance(encoded, str):
        raise ValueError("Route geometry is not an encoded polyline.")
    path = decode_polyline(encoded)  # same format as Google's, 5 decimal places (elevation is off)
    if len(path) < 2:
        raise ValueError("Route geometry has fewer than two points.")
    summary = raw["summary"]
    raw_segments = raw.get("segments", [])
    return Route(
        labels=(),
        description=_describe(raw_segments),
        distance_m=_number(summary["distance"]),
        duration_s=_number(summary["duration"]),
        encoded_polyline=encoded,
        path=path,
        legs=tuple(
            _parse_segment(segment, path, only_segment=len(raw_segments) == 1) for segment in raw_segments
        ),
    )


class OpenRouteServiceRoutesService:
    """Driving routes for a heavy goods vehicle. Implements the planner's ``RoutesProvider``."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = _require_key(api_key)
        self._timeout_seconds = timeout_seconds
        self._http = UpstreamClient(PROVIDER_NAME, timeout_seconds=timeout_seconds, client=client)

    def compute_routes(
        self,
        origin: Coordinates,
        destination: Coordinates,
        departure_time: datetime | None,
    ) -> list[Route]:
        """Return the best route first, then alternatives when the trip is short enough to ask.

        ``departure_time`` is ignored (ORS has no traffic model). Raises ``RouteNotFoundError`` when
        ORS cannot find a route or cannot match a point to a road.
        """
        ask_for_alternatives = haversine_m(origin, destination) <= ALTERNATIVES_MAX_STRAIGHT_LINE_M
        response = self._send(origin, destination, alternatives=ask_for_alternatives)
        if ask_for_alternatives and response.status_code >= 400 and _error_code(response) == CODE_LIMIT_EXCEEDED:
            response = self._send(origin, destination, alternatives=False)

        if response.status_code >= 400:
            self._raise_for_error(response)

        payload = self._http.parse_json(response)
        if not isinstance(payload, dict):
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable response.")
        raw_routes = payload.get("routes")
        if not raw_routes:
            raise RouteNotFoundError()
        try:
            return [parse_route(raw) for raw in raw_routes]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            logger.error("%s returned a route that could not be parsed (%s).", PROVIDER_NAME, type(exc).__name__)
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable route.") from None

    def _send(self, origin: Coordinates, destination: Coordinates, *, alternatives: bool) -> httpx.Response:
        body: dict[str, Any] = {
            # ORS takes [longitude, latitude], the reverse of Google.
            "coordinates": [[origin.longitude, origin.latitude], [destination.longitude, destination.latitude]],
            "elevation": False,  # keeps the encoded geometry two-dimensional
            "instructions": True,  # the steps carry the per-stretch distance and time
            "geometry": True,
            "units": "m",
        }
        options: dict[str, Any] = {}
        if alternatives:
            body["alternative_routes"] = {"target_count": REQUESTED_ALTERNATIVES}
            options["timeout"] = max(self._timeout_seconds, ALTERNATIVES_TIMEOUT_SECONDS)
        return self._http.request(
            "POST",
            DIRECTIONS_URL,
            json=body,
            headers={"Authorization": self._api_key},
            raise_for_client_error=False,
            **options,
        )

    @staticmethod
    def _raise_for_error(response: httpx.Response) -> None:
        code = _error_code(response)
        if code in CODES_NO_ROUTE:
            raise RouteNotFoundError()
        if code == CODE_LIMIT_EXCEEDED:
            logger.warning("%s refused a request because a limit was exceeded.", PROVIDER_NAME)
            raise RouteNotFoundError(f"{PROVIDER_NAME} cannot route a trip between locations this far apart.")
        _raise_for_rejection(response)
