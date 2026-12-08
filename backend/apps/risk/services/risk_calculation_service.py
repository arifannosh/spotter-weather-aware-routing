"""Risk for whole routes: classify every checkpoint, then total up each route.

The single entry point used both by ``POST /api/risk/calculate/`` and by the full trip analysis, so the
two can never disagree.
"""

from collections.abc import Sequence

from apps.risk.domain import RouteRiskAssessment, RouteRiskInput
from apps.risk.services.route_risk_aggregation_service import aggregate_route
from apps.risk.services.weather_risk_service import assess_checkpoint


def calculate_route_risk(route: RouteRiskInput, load_weight_lb: float) -> RouteRiskAssessment:
    checkpoint_risks = [
        assess_checkpoint(
            checkpoint_id=cp.checkpoint_id,
            distance_from_origin_miles=cp.distance_from_origin_miles,
            reading=cp.reading,
            load_weight_lb=load_weight_lb,
            unavailable_note=cp.unavailable_note,
        )
        for cp in route.checkpoints
    ]
    return aggregate_route(route_id=route.route_id, duration_seconds=route.duration_seconds, checkpoints=checkpoint_risks)


def calculate_route_risks(routes: Sequence[RouteRiskInput], load_weight_lb: float) -> list[RouteRiskAssessment]:
    return [calculate_route_risk(route, load_weight_lb) for route in routes]
