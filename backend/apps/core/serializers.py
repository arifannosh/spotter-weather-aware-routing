from rest_framework import serializers


class HealthSerializer(serializers.Serializer):
    """Shape of the health-check response."""

    status = serializers.CharField()
    service = serializers.CharField()
