from django.urls import path

from apps.weather.views import WeatherCheckpointsView

urlpatterns = [
    path("weather/checkpoints/", WeatherCheckpointsView.as_view(), name="weather-checkpoints"),
]
