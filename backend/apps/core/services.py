"""Health reporting logic, kept out of the view so it can be tested and extended in isolation."""

from dataclasses import dataclass

SERVICE_NAME = "weather-aware-truck-routing-api"


@dataclass(frozen=True)
class HealthReport:
    status: str
    service: str


def get_health_report() -> HealthReport:
    """Liveness report: the process is up and able to serve requests.

    Deliberately does NOT call Google or Open-Meteo. A health probe must be cheap and must
    not burn quota or turn an upstream outage into an apparent outage of this service.
    """
    return HealthReport(status="ok", service=SERVICE_NAME)
