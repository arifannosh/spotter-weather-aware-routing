from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.serializers import HealthSerializer
from apps.core.services import get_health_report


class HealthCheckView(APIView):
    """GET /api/health/ - liveness probe. The view only translates HTTP <-> service."""

    def get(self, request: Request) -> Response:
        report = get_health_report()
        return Response(HealthSerializer(report).data)
