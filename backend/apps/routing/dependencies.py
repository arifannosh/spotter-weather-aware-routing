"""Builds service objects from Django settings (kept out of the services so they stay testable)."""

from django.conf import settings

from apps.routing.services.geocoding_service import GoogleGeocodingService
from apps.routing.services.google_routes_service import GoogleRoutesService
from apps.routing.services.openrouteservice_service import (
    OpenRouteServiceGeocodingService,
    OpenRouteServiceRoutesService,
)
from apps.routing.services.route_planner_service import RoutePlannerService

# Shown to the user whenever OpenRouteService is the provider, so its limits are never hidden.
OPENROUTESERVICE_NOTICE = (
    "Routes and travel times come from OpenRouteService, a free test provider. It has no live traffic, so "
    "arrival times use typical road speeds, and it offers alternative routes only for trips under about 100 km."
)


def build_google_route_planner() -> RoutePlannerService:
    """Raises ``ServiceNotConfiguredError`` if the Google key is not set."""
    timeout = settings.UPSTREAM_TIMEOUT_SECONDS
    return RoutePlannerService(
        geocoder=GoogleGeocodingService(settings.GOOGLE_GEOCODING_API_KEY, timeout_seconds=timeout),
        routes_provider=GoogleRoutesService(settings.GOOGLE_ROUTES_API_KEY, timeout_seconds=timeout),
    )


def build_openrouteservice_route_planner() -> RoutePlannerService:
    """Raises ``ServiceNotConfiguredError`` if the OpenRouteService key is not set."""
    timeout = settings.UPSTREAM_TIMEOUT_SECONDS
    return RoutePlannerService(
        geocoder=OpenRouteServiceGeocodingService(settings.OPENROUTESERVICE_API_KEY, timeout_seconds=timeout),
        routes_provider=OpenRouteServiceRoutesService(settings.OPENROUTESERVICE_API_KEY, timeout_seconds=timeout),
        provider_notices=(OPENROUTESERVICE_NOTICE,),
    )


def build_route_planner() -> RoutePlannerService:
    """The planner for the provider chosen by ``ROUTING_PROVIDER`` (Google unless set otherwise)."""
    if settings.ROUTING_PROVIDER == "openrouteservice":
        return build_openrouteservice_route_planner()
    return build_google_route_planner()
