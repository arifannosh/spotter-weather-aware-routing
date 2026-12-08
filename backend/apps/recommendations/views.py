from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.recommendations.dependencies import build_forecast_timeline_service, build_trip_analysis_service
from apps.recommendations.serializers import (
    ForecastTimelineRequestSerializer,
    RecommendRoutesRequestSerializer,
    serialize_forecast_timeline,
    serialize_trip_analysis,
)


class RecommendRoutesView(APIView):
    """POST /api/routes/recommend/ - routes, weather at arrival, risk and a recommendation in one call."""

    def post(self, request: Request) -> Response:
        inputs = RecommendRoutesRequestSerializer(data=request.data)
        inputs.is_valid(raise_exception=True)
        data = inputs.validated_data

        analysis = build_trip_analysis_service().analyze(
            origin_query=data["origin"],
            destination_query=data["destination"],
            departure_time=data["departure_time"],
            checkpoint_interval_miles=data["checkpoint_interval_miles"],
            load_weight_lb=data["load_weight_lb"],
        )
        return Response(serialize_trip_analysis(analysis))


class ForecastTimelineView(APIView):
    """POST /api/routes/forecast-timeline/ - the analysed routes again for every departure 0 to 48 hours later."""

    def post(self, request: Request) -> Response:
        inputs = ForecastTimelineRequestSerializer(data=request.data)
        inputs.is_valid(raise_exception=True)
        data = inputs.validated_data

        timeline = build_forecast_timeline_service().build(
            inputs.to_routes(),
            data["load_weight_lb"],
            max_offset_hours=data["max_offset_hours"],
        )
        return Response(serialize_forecast_timeline(timeline))
