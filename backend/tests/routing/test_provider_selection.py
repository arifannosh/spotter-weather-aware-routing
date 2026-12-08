"""``ROUTING_PROVIDER`` chooses the provider; Google stays the default and nothing falls back silently."""

import pytest

from apps.core.exceptions import ServiceNotConfiguredError
from apps.routing.dependencies import (
    OPENROUTESERVICE_NOTICE,
    build_google_route_planner,
    build_openrouteservice_route_planner,
    build_route_planner,
)
from apps.routing.services.geocoding_service import GoogleGeocodingService
from apps.routing.services.google_routes_service import GoogleRoutesService
from apps.routing.services.openrouteservice_service import (
    OpenRouteServiceGeocodingService,
    OpenRouteServiceRoutesService,
)


def test_the_test_settings_use_google_whatever_the_developers_env_file_says(settings):
    assert settings.ROUTING_PROVIDER == "google"
    assert settings.OPENROUTESERVICE_API_KEY == ""


def test_google_is_the_default_provider(settings):
    settings.GOOGLE_ROUTES_API_KEY = "g-key"
    settings.GOOGLE_GEOCODING_API_KEY = "g-key"

    planner = build_route_planner()

    assert isinstance(planner._geocoder, GoogleGeocodingService)
    assert isinstance(planner._routes_provider, GoogleRoutesService)
    assert planner._provider_notices == ()


def test_openrouteservice_is_used_when_selected_and_carries_its_notice(settings):
    settings.ROUTING_PROVIDER = "openrouteservice"
    settings.OPENROUTESERVICE_API_KEY = "ors-key"

    planner = build_route_planner()

    assert isinstance(planner._geocoder, OpenRouteServiceGeocodingService)
    assert isinstance(planner._routes_provider, OpenRouteServiceRoutesService)
    assert planner._provider_notices == (OPENROUTESERVICE_NOTICE,)


def test_the_notice_states_the_limits_plainly():
    assert "no live traffic" in OPENROUTESERVICE_NOTICE
    assert "100 km" in OPENROUTESERVICE_NOTICE


def test_a_selected_provider_without_its_key_is_not_configured_and_never_falls_back_to_google(settings):
    settings.ROUTING_PROVIDER = "openrouteservice"
    settings.OPENROUTESERVICE_API_KEY = ""
    settings.GOOGLE_ROUTES_API_KEY = "g-key"  # a working Google key must not rescue it
    settings.GOOGLE_GEOCODING_API_KEY = "g-key"

    with pytest.raises(ServiceNotConfiguredError, match="OPENROUTESERVICE_API_KEY"):
        build_route_planner()


def test_google_without_its_key_is_not_configured_even_if_an_openrouteservice_key_exists(settings):
    settings.GOOGLE_ROUTES_API_KEY = ""
    settings.GOOGLE_GEOCODING_API_KEY = ""
    settings.OPENROUTESERVICE_API_KEY = "ors-key"

    with pytest.raises(ServiceNotConfiguredError, match="GOOGLE_ROUTES_API_KEY"):
        build_route_planner()


def test_each_builder_is_specific_to_its_provider_whatever_the_setting_says(settings):
    settings.ROUTING_PROVIDER = "openrouteservice"
    settings.OPENROUTESERVICE_API_KEY = "ors-key"
    settings.GOOGLE_ROUTES_API_KEY = "g-key"
    settings.GOOGLE_GEOCODING_API_KEY = "g-key"

    assert isinstance(build_google_route_planner()._routes_provider, GoogleRoutesService)
    assert isinstance(build_openrouteservice_route_planner()._routes_provider, OpenRouteServiceRoutesService)
