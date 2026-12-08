"""Google Routes API (v2 ``computeRoutes``) integration.

Requests the default route plus the provider's alternatives for a DRIVE trip and converts the
response into ``Route`` domain objects. Nothing is invented: if Google returns one route, this
returns one route.

The request uses ``TRAFFIC_AWARE`` routing so leg durations reflect expected traffic at the
departure time. Google only gives *steps* a static (traffic-free) duration; the checkpoint
service scales step durations to the traffic-aware leg duration.
"""

import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from apps.core.exceptions import ExternalServiceError, ServiceNotConfiguredError
from apps.core.geo import Coordinates
from apps.core.upstream import UpstreamClient
from apps.routing.domain import Route, RouteLeg, RouteStep
from apps.routing.errors import RouteNotFoundError
from apps.routing.geometry import decode_polyline

logger = logging.getLogger(__name__)

COMPUTE_ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
PROVIDER_NAME = "Google Routes"

# The API has no default field list: a mask is mandatory, and narrower masks cost less.
FIELD_MASK = ",".join(
    [
        "routes.routeLabels",
        "routes.description",
        "routes.distanceMeters",
        "routes.duration",
        "routes.polyline.encodedPolyline",
        "routes.legs.distanceMeters",
        "routes.legs.duration",
        "routes.legs.staticDuration",
        "routes.legs.polyline.encodedPolyline",
        "routes.legs.steps.distanceMeters",
        "routes.legs.steps.staticDuration",
        "routes.legs.steps.polyline.encodedPolyline",
    ]
)

_DURATION_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)s$")


def parse_duration_seconds(value: Any) -> float | None:
    """Parse a protobuf duration string such as ``"165s"`` or ``"3.5s"``. ``None`` if absent."""
    if value is None:
        return None
    match = _DURATION_PATTERN.match(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError("Unrecognised duration format.")
    return float(match.group(1))


def _parse_distance_m(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ValueError("Unrecognised distance format.")
    distance = float(value)
    if distance < 0:
        raise ValueError("Negative distance.")
    return distance


def _decode_optional(container: Any) -> tuple[Coordinates, ...]:
    """Decode ``{"encodedPolyline": "..."}`` if present, else an empty path."""
    if not container:
        return ()
    return decode_polyline(container["encodedPolyline"])


def _parse_step(raw: dict[str, Any]) -> RouteStep:
    return RouteStep(
        path=_decode_optional(raw.get("polyline")),
        distance_m=_parse_distance_m(raw.get("distanceMeters")),
        static_duration_s=parse_duration_seconds(raw.get("staticDuration")),
    )


def _parse_leg(raw: dict[str, Any]) -> RouteLeg:
    return RouteLeg(
        path=_decode_optional(raw.get("polyline")),
        distance_m=_parse_distance_m(raw.get("distanceMeters")),
        duration_s=parse_duration_seconds(raw.get("duration")),
        static_duration_s=parse_duration_seconds(raw.get("staticDuration")),
        steps=tuple(_parse_step(step) for step in raw.get("steps", [])),
    )


def parse_route(raw: dict[str, Any]) -> Route:
    """Convert one entry of the response's ``routes`` array. Raises on missing required fields."""
    encoded = raw["polyline"]["encodedPolyline"]
    path = decode_polyline(encoded)
    if len(path) < 2:
        raise ValueError("Route polyline has fewer than two points.")
    distance_m = _parse_distance_m(raw["distanceMeters"])
    duration_s = parse_duration_seconds(raw["duration"])
    if distance_m is None or duration_s is None:
        raise ValueError("Route is missing distance or duration.")
    description = raw.get("description")
    return Route(
        labels=tuple(str(label) for label in raw.get("routeLabels", [])),
        description=description if isinstance(description, str) else None,
        distance_m=distance_m,
        duration_s=duration_s,
        encoded_polyline=encoded,
        path=path,
        legs=tuple(_parse_leg(leg) for leg in raw.get("legs", [])),
    )


def _waypoint(position: Coordinates) -> dict[str, Any]:
    return {"location": {"latLng": {"latitude": position.latitude, "longitude": position.longitude}}}


class GoogleRoutesService:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ServiceNotConfiguredError(
                "Google Routes is not configured on the server. Set GOOGLE_ROUTES_API_KEY."
            )
        self._api_key = api_key
        self._http = UpstreamClient(PROVIDER_NAME, timeout_seconds=timeout_seconds, client=client)

    def compute_routes(
        self,
        origin: Coordinates,
        destination: Coordinates,
        departure_time: datetime | None,
    ) -> list[Route]:
        """Return the default route first, then any alternatives the provider offers.

        ``departure_time`` must be in the future; pass ``None`` to depart "now" (the provider
        rejects past times for driving). Raises ``RouteNotFoundError`` when no route exists.
        """
        body: dict[str, Any] = {
            "origin": _waypoint(origin),
            "destination": _waypoint(destination),
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "computeAlternativeRoutes": True,
            "polylineEncoding": "ENCODED_POLYLINE",
        }
        if departure_time is not None:
            body["departureTime"] = departure_time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        response = self._http.request(
            "POST",
            COMPUTE_ROUTES_URL,
            json=body,
            # The key travels in a header, never in the URL, so it cannot appear in access logs.
            headers={"X-Goog-Api-Key": self._api_key, "X-Goog-FieldMask": FIELD_MASK},
        )
        payload = self._http.parse_json(response)
        if not isinstance(payload, dict):
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable response.")

        raw_routes = payload.get("routes")
        if not raw_routes:  # the documented "no route could be found" answer: an empty/absent array
            raise RouteNotFoundError()
        try:
            return [parse_route(raw) for raw in raw_routes]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            logger.error("%s returned a route that could not be parsed (%s).", PROVIDER_NAME, type(exc).__name__)
            raise ExternalServiceError(f"{PROVIDER_NAME} returned an unreadable route.") from None
