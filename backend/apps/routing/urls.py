from django.urls import path

from apps.routing.views import RouteAlternativesView

urlpatterns = [
    path("routes/alternatives/", RouteAlternativesView.as_view(), name="route-alternatives"),
]
