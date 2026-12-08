"""Test helpers: polyline encoding and builders for provider-shaped JSON.

IMPORTANT: payloads built here follow the field names and formats in Google's published
reference for Routes API v2 and Geocoding API v3, but their VALUES are synthetic test data.
They are not captured from live Google responses. The single genuine documented example used
in tests is declared separately as ``DOCUMENTED_ROUTES_EXAMPLE``.
"""

import math
from collections.abc import Sequence
from typing import Any

from apps.core.geo import EARTH_RADIUS_M, METERS_PER_MILE, Coordinates
from apps.routing.domain import TravelSegment

MILES_PER_DEGREE_LATITUDE = math.radians(1) * EARTH_RADIUS_M / METERS_PER_MILE

# Verbatim from Google's Routes API documentation (compute_route_directions page).
DOCUMENTED_ROUTES_EXAMPLE: dict[str, Any] = {
    "routes": [
        {
            "distanceMeters": 772,
            "duration": "165s",
            "polyline": {"encodedPolyline": "ipkcFfichVnP@j@BLoFVwM{E?"},
        }
    ]
}


def _encode_value(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chars: list[str] = []
    while value >= 0x20:
        chars.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chars.append(chr(value + 63))
    return "".join(chars)


def encode_polyline(points: Sequence[Coordinates], precision: int = 5) -> str:
    factor = 10**precision
    previous_lat = previous_lng = 0
    encoded: list[str] = []
    for point in points:
        lat, lng = round(point.latitude * factor), round(point.longitude * factor)
        encoded.append(_encode_value(lat - previous_lat))
        encoded.append(_encode_value(lng - previous_lng))
        previous_lat, previous_lng = lat, lng
    return "".join(encoded)


def meridian_path(start_lat: float, miles: float, *, points: int = 4, lng: float = -100.0) -> tuple[Coordinates, ...]:
    """A straight north-bound path of roughly ``miles`` length starting at ``start_lat``."""
    span = miles / MILES_PER_DEGREE_LATITUDE
    return tuple(Coordinates(start_lat + span * i / (points - 1), lng) for i in range(points))


def make_segment(miles: float, hours: float, *, start_lat: float = 30.0) -> TravelSegment:
    """A segment of exactly ``miles`` / ``hours`` whose path runs north from ``start_lat``."""
    return TravelSegment(
        distance_m=miles * METERS_PER_MILE,
        duration_s=hours * 3600,
        path=meridian_path(start_lat, miles),
    )


def chain_segments(*specs: tuple[float, float]) -> list[TravelSegment]:
    """Consecutive (miles, hours) segments; each starts where the previous one ended."""
    segments: list[TravelSegment] = []
    lat = 30.0
    for miles, hours in specs:
        segment = make_segment(miles, hours, start_lat=lat)
        segments.append(segment)
        lat = segment.path[-1].latitude
    return segments


def route_payload(
    *,
    miles: float,
    hours: float,
    legs: int = 1,
    steps_per_leg: int = 3,
    traffic_factor: float = 1.0,
    start_lat: float = 30.0,
    lng: float = -100.0,
    description: str | None = "via I-99",
    labels: Sequence[str] = ("DEFAULT_ROUTE",),
    include_steps: bool = True,
    include_legs: bool = True,
) -> dict[str, Any]:
    """One entry of a Routes API ``routes`` array, in the documented schema (synthetic values).

    ``traffic_factor`` > 1 makes leg durations longer than the sum of the (static) step durations.
    """
    leg_miles = miles / legs
    leg_seconds = hours * 3600 / legs
    step_static_seconds = leg_seconds / traffic_factor / steps_per_leg
    leg_payloads: list[dict[str, Any]] = []
    lat = start_lat

    for _ in range(legs):
        leg_path = meridian_path(lat, leg_miles, points=steps_per_leg + 1, lng=lng)
        leg: dict[str, Any] = {
            "distanceMeters": round(leg_miles * METERS_PER_MILE),
            "duration": f"{leg_seconds}s",
            "staticDuration": f"{leg_seconds / traffic_factor}s",
            "polyline": {"encodedPolyline": encode_polyline(leg_path)},
        }
        if include_steps:
            leg["steps"] = [
                {
                    "distanceMeters": round(leg_miles / steps_per_leg * METERS_PER_MILE),
                    "staticDuration": f"{step_static_seconds}s",
                    "polyline": {"encodedPolyline": encode_polyline(leg_path[i : i + 2])},
                }
                for i in range(steps_per_leg)
            ]
        leg_payloads.append(leg)
        lat = leg_path[-1].latitude

    route: dict[str, Any] = {
        "distanceMeters": round(miles * METERS_PER_MILE),
        "duration": f"{hours * 3600}s",
        "polyline": {"encodedPolyline": encode_polyline(meridian_path(start_lat, miles, points=steps_per_leg * legs + 1, lng=lng))},
        "routeLabels": list(labels),
    }
    if description is not None:
        route["description"] = description
    if include_legs:
        route["legs"] = leg_payloads
    return route


def geocode_payload(address: str, lat: float, lng: float, *, partial: bool = False) -> dict[str, Any]:
    """A Geocoding API v3 'OK' body in the documented schema (synthetic values)."""
    result: dict[str, Any] = {
        "formatted_address": address,
        "geometry": {"location": {"lat": lat, "lng": lng}, "location_type": "ROOFTOP"},
        "place_id": "test-place-id",
        "types": ["locality"],
    }
    if partial:
        result["partial_match"] = True
    return {"status": "OK", "results": [result]}


# --- OpenRouteService ------------------------------------------------------------------------------
#
# The two error bodies below are REAL: they were captured from api.heigit.org with key-less and
# invalid-key requests. Every other ORS payload built here follows ORS's published response format
# (routes -> segments -> steps with way_points; Pelias GeoJSON for geocoding) with SYNTHETIC values. No
# authenticated ORS response was available when these tests were written.

ORS_REAL_401_BODY: dict[str, Any] = {"error": "Authorization field missing"}  # HTTP 401, no key sent
ORS_REAL_403_BODY: dict[str, Any] = {"error": "Access to this API has been disallowed"}  # HTTP 403, invalid key


def ors_route_payload(
    *,
    miles: float,
    hours: float,
    steps: int = 3,
    start_lat: float = 30.0,
    lng: float = -100.0,
    names: Sequence[str] | None = None,
) -> dict[str, Any]:
    """One entry of an ORS directions ``routes`` array for a two-waypoint trip (one segment).

    The geometry has ``steps + 1`` points; step ``i`` runs from point ``i`` to ``i + 1`` and a final
    zero-length "arrive" step sits on the last point, as ORS describes.
    """
    path = meridian_path(start_lat, miles, points=steps + 1, lng=lng)
    meters = miles * METERS_PER_MILE
    seconds = hours * 3600
    road_names = list(names) if names is not None else ["I 99"] * steps
    step_list: list[dict[str, Any]] = [
        {
            "distance": meters / steps,
            "duration": seconds / steps,
            "type": 11 if index == 0 else 6,
            "instruction": "Head north" if index == 0 else "Continue straight",
            "name": road_names[index],
            "way_points": [index, index + 1],
        }
        for index in range(steps)
    ]
    step_list.append(
        {
            "distance": 0.0,
            "duration": 0.0,
            "type": 10,
            "instruction": "Arrive at your destination",
            "name": "-",
            "way_points": [steps, steps],
        }
    )
    return {
        "summary": {"distance": meters, "duration": seconds},
        "segments": [{"distance": meters, "duration": seconds, "steps": step_list}],
        "geometry": encode_polyline(path),
        "way_points": [0, steps],
    }


def pelias_payload(label: str, lat: float, lng: float, *, match_type: str = "exact") -> dict[str, Any]:
    """A Pelias GeoJSON ``FeatureCollection`` with one result (synthetic values). Coordinates are [lon, lat]."""
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lng, lat]},
                "properties": {"label": label, "confidence": 1, "match_type": match_type, "accuracy": "centroid"},
            }
        ],
    }


# --- Weather ---------------------------------------------------------------------------------------

from collections.abc import Callable  # noqa: E402

from apps.weather.domain import HourlySeries  # noqa: E402

Number = float | None
ValueSource = float | None | Callable[[int], Number]


def _column(source: ValueSource, hours: int) -> tuple[Number, ...]:
    return tuple(source(i) if callable(source) else source for i in range(hours))


def hourly_series(
    start_epoch: int,
    hours: int,
    *,
    wind: ValueSource = 0.0,
    rain: ValueSource = 0.0,
    showers: ValueSource = 0.0,
    snow: ValueSource = 0.0,
) -> HourlySeries:
    """An hourly series in provider units (km/h, mm, cm). Each value may be a constant or f(hour_index)."""
    return HourlySeries(
        times=tuple(start_epoch + 3600 * i for i in range(hours)),
        wind_kmh=_column(wind, hours),
        rain_mm=_column(rain, hours),
        showers_mm=_column(showers, hours),
        snowfall_cm=_column(snow, hours),
    )


def open_meteo_item(start_epoch: int, hours: int, *, wind: ValueSource = 5.0, snow: ValueSource = 0.0) -> dict[str, Any]:
    """One location of an Open-Meteo response in the documented format (synthetic values)."""
    series = hourly_series(start_epoch, hours, wind=wind, snow=snow)
    return {
        "latitude": 41.88,
        "longitude": -87.63,
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "hourly_units": {"time": "unixtime", "wind_speed_10m": "km/h", "rain": "mm", "showers": "mm", "snowfall": "cm"},
        "hourly": {
            "time": list(series.times),
            "wind_speed_10m": list(series.wind_kmh),
            "rain": list(series.rain_mm),
            "showers": list(series.showers_mm),
            "snowfall": list(series.snowfall_cm),
        },
    }
