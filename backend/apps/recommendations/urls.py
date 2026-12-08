from django.urls import path

from apps.recommendations.views import ForecastTimelineView, RecommendRoutesView

urlpatterns = [
    path("routes/recommend/", RecommendRoutesView.as_view(), name="route-recommend"),
    path("routes/forecast-timeline/", ForecastTimelineView.as_view(), name="route-forecast-timeline"),
]
