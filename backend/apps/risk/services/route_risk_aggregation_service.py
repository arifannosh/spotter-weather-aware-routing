"""Route-level risk: how many MILES of the route sit at each risk level.

Checkpoints are samples, and spacing is not always equal (the last gap is usually shorter), so counting
checkpoints would misstate how much road is affected. Instead every stretch of road takes the weather of
its NEAREST checkpoint, measured along the route:

* A checkpoint stands for the road halfway back to the previous checkpoint and halfway on to the next.
* The first checkpoint also stands for everything back to the origin (the origin has no forecast of its
  own) and the last checkpoint (the destination) for everything up to the end of the route.

So the stretches tile the whole route exactly once: their lengths add up to the route length.

Average risk is the distance-weighted mean of the ordinal scores (Low 1, Moderate 2, High 3, Severe 4,
No Travel 5) over the miles that have a forecast. Stretches with no forecast are reported separately as
``unknown_miles``. They are never counted as any risk level and never enter the average.
"""

import math
from collections.abc import Sequence
from dataclasses import replace

from apps.risk.domain import CheckpointRisk, RiskLevel, RouteRiskAssessment, RouteRiskSummary

_DECIMALS = 3


def represented_stretches(distances: Sequence[float]) -> list[tuple[float, float]]:
    """(from_mile, to_mile) of the road each checkpoint stands for.

    ``distances`` are the checkpoints' distances from the origin: positive and strictly increasing.
    """
    if not distances:
        raise ValueError("A route needs at least one checkpoint.")
    previous = 0.0
    for distance in distances:
        if not math.isfinite(distance) or distance <= previous:
            raise ValueError("Checkpoint distances must be positive, finite and strictly increasing.")
        previous = distance

    boundaries = [0.0, *((a + b) / 2 for a, b in zip(distances, distances[1:])), distances[-1]]
    return list(zip(boundaries, boundaries[1:]))


def aggregate_route(
    *,
    route_id: str,
    duration_seconds: float,
    checkpoints: Sequence[CheckpointRisk],
) -> RouteRiskAssessment:
    """Combine a route's checkpoint risks (in route order) into miles per level and an average."""
    stretches = represented_stretches([c.distance_from_origin_miles for c in checkpoints])

    miles_by_level = dict.fromkeys(RiskLevel, 0.0)
    unknown_miles = 0.0
    weighted_score = 0.0
    updated: list[CheckpointRisk] = []

    for checkpoint, (start, end) in zip(checkpoints, stretches):
        miles = end - start
        if checkpoint.level is None:
            unknown_miles += miles
        else:
            miles_by_level[checkpoint.level] += miles
            weighted_score += int(checkpoint.level) * miles
        updated.append(
            replace(checkpoint, represented_from_miles=round(start, _DECIMALS), represented_to_miles=round(end, _DECIMALS))
        )

    assessed_miles = sum(miles_by_level.values())
    levels = [c.level for c in checkpoints if c.level is not None]
    summary = RouteRiskSummary(
        route_id=route_id,
        total_distance_miles=round(stretches[-1][1], _DECIMALS),
        duration_seconds=duration_seconds,
        miles_by_level={level: round(miles, _DECIMALS) for level, miles in miles_by_level.items()},
        unknown_miles=round(unknown_miles, _DECIMALS),
        assessed_miles=round(assessed_miles, _DECIMALS),
        average_risk=round(weighted_score / assessed_miles, _DECIMALS) if assessed_miles > 0 else None,
        highest_level=max(levels) if levels else None,
    )
    return RouteRiskAssessment(summary=summary, checkpoints=tuple(updated))
