from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.routing.dependencies import build_route_planner
from apps.routing.serializers import RouteAlternativesRequestSerializer, serialize_alternatives


class RouteAlternativesView(APIView):
    """POST /api/routes/alternatives/ - up to three routes with weather checkpoints."""

    def post(self, request: Request) -> Response:
        inputs = RouteAlternativesRequestSerializer(data=request.data)
        inputs.is_valid(raise_exception=True)
        data = inputs.validated_data

        result = build_route_planner().plan(
            origin_query=data["origin"],
            destination_query=data["destination"],
            departure_time=data["departure_time"],
            checkpoint_interval_miles=data["checkpoint_interval_miles"],
        )
        return Response(serialize_alternatives(result))
