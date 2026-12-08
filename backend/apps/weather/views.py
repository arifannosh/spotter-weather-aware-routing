from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.weather.dependencies import build_weather_service
from apps.weather.serializers import WeatherCheckpointsRequestSerializer, serialize_weather


class WeatherCheckpointsView(APIView):
    """POST /api/weather/checkpoints/ - weather at each checkpoint's estimated arrival time."""

    def post(self, request: Request) -> Response:
        inputs = WeatherCheckpointsRequestSerializer(data=request.data)
        inputs.is_valid(raise_exception=True)

        results = build_weather_service().get_weather(inputs.to_requests())
        return Response(serialize_weather(results))
