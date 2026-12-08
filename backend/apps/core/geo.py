"""Small, dependency-free geographic primitives shared by every app."""

import math
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_008.8
METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class Coordinates:
    """A WGS84 position. Construction fails for out-of-range or non-finite values."""

    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        # Written as a positive range check so NaN (which fails every comparison) is rejected too.
        if not -90.0 <= self.latitude <= 90.0:
            raise ValueError(f"Latitude must be between -90 and 90, got {self.latitude}.")
        if not -180.0 <= self.longitude <= 180.0:
            raise ValueError(f"Longitude must be between -180 and 180, got {self.longitude}.")


def haversine_m(start: Coordinates, end: Coordinates) -> float:
    """Great-circle distance between two points, in meters."""
    lat1, lat2 = math.radians(start.latitude), math.radians(end.latitude)
    d_lat = lat2 - lat1
    d_lng = math.radians(end.longitude - start.longitude)
    a = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def meters_to_miles(meters: float) -> float:
    return meters / METERS_PER_MILE


def miles_to_meters(miles: float) -> float:
    return miles * METERS_PER_MILE
