from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.risk.serializers import RiskCalculateRequestSerializer, serialize_risk_calculation
from apps.risk.services.risk_calculation_service import calculate_route_risks


class RiskCalculateView(APIView):
    """POST /api/risk/calculate/ - risk levels and risk miles from weather values already in hand.

    Makes no outside calls, so it is fast and free to repeat (for example with a different load weight).
    """

    def post(self, request: Request) -> Response:
        inputs = RiskCalculateRequestSerializer(data=request.data)
        inputs.is_valid(raise_exception=True)
        load_weight_lb = inputs.validated_data["load_weight_lb"]

        assessments = calculate_route_risks(inputs.to_route_inputs(), load_weight_lb)
        return Response(serialize_risk_calculation(load_weight_lb, assessments))
