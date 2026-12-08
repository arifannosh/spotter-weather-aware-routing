"""Root URL configuration. Each app owns its routes; this file only mounts them."""

from django.urls import include, path

urlpatterns = [
    path("api/", include("apps.core.urls")),
    path("api/", include("apps.routing.urls")),
    path("api/", include("apps.weather.urls")),
    path("api/", include("apps.risk.urls")),
    path("api/", include("apps.recommendations.urls")),
]
