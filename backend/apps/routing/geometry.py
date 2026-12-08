"""Route geometry processing: polyline decoding, path length and interpolation."""

from collections.abc import Sequence

from apps.core.geo import Coordinates, haversine_m


def decode_polyline(encoded: str, precision: int = 5) -> tuple[Coordinates, ...]:
    """Decode Google's encoded-polyline format into coordinates.

    Raises ``ValueError`` for truncated or non-polyline input, so corrupt provider data is
    rejected instead of producing a wrong path.
    """
    factor = 10**precision
    index = 0
    latitude = 0
    longitude = 0
    points: list[Coordinates] = []

    def read_delta() -> int:
        nonlocal index
        result = 0
        shift = 0
        while True:
            if index >= len(encoded):
                raise ValueError("Malformed polyline: ended in the middle of a value.")
            chunk = ord(encoded[index]) - 63
            index += 1
            if not 0 <= chunk <= 63:
                raise ValueError("Malformed polyline: contains an invalid character.")
            result |= (chunk & 0x1F) << shift
            shift += 5
            if chunk < 0x20:
                break
        return ~(result >> 1) if result & 1 else result >> 1

    while index < len(encoded):
        latitude += read_delta()
        longitude += read_delta()
        points.append(Coordinates(latitude / factor, longitude / factor))
    return tuple(points)


def path_length_m(path: Sequence[Coordinates]) -> float:
    """Total great-circle length of a path, in meters."""
    return sum(haversine_m(start, end) for start, end in zip(path, path[1:]))


def point_along_path(path: Sequence[Coordinates], fraction: float) -> Coordinates:
    """Position at ``fraction`` (0 to 1) of the path's length, interpolated between vertices."""
    if not path:
        raise ValueError("Cannot interpolate along an empty path.")
    fraction = min(1.0, max(0.0, fraction))
    total = path_length_m(path)
    if len(path) == 1 or total == 0 or fraction == 0:
        return path[0]
    if fraction == 1:
        return path[-1]

    target = total * fraction
    travelled = 0.0
    for start, end in zip(path, path[1:]):
        leg = haversine_m(start, end)
        if leg > 0 and travelled + leg >= target:
            ratio = (target - travelled) / leg
            return Coordinates(
                start.latitude + (end.latitude - start.latitude) * ratio,
                start.longitude + (end.longitude - start.longitude) * ratio,
            )
        travelled += leg
    return path[-1]
