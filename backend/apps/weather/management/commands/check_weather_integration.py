"""Live smoke test of the Open-Meteo integration. Needs internet access but NO API key.

    python manage.py check_weather_integration

Requests the real forecast for a few well-known cities at arrival times 3, 24 and 100 hours from now
and prints the values with the hourly timestamp that was selected for each. It also demonstrates that
an arrival time beyond the 16-day forecast horizon is reported as unavailable (not guessed).
"""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.core.exceptions import ApplicationError
from apps.core.geo import Coordinates
from apps.weather.dependencies import build_weather_service
from apps.weather.domain import CheckpointForecastRequest

CITIES = {
    "Chicago": Coordinates(41.8781, -87.6298),
    "Denver": Coordinates(39.7392, -104.9903),
    "Minneapolis": Coordinates(44.9778, -93.2650),
}


class Command(BaseCommand):
    help = "Call the real Open-Meteo API once and summarise the result."

    def handle(self, *args, **options):
        now = timezone.now()
        requests = []
        for city, position in CITIES.items():
            for hours in (3, 24, 100):
                requests.append(CheckpointForecastRequest(f"{city}+{hours}h", position, now + timedelta(hours=hours)))
        requests.append(CheckpointForecastRequest("Chicago+20days", CITIES["Chicago"], now + timedelta(days=20)))

        try:
            results = build_weather_service().get_weather(requests, now=now)
        except ApplicationError as exc:
            raise CommandError(f"[{exc.code}] {exc.message}") from exc

        self.stdout.write(f"{'checkpoint':<18}{'arrival (UTC)':<18}{'forecast hour':<18}{'wind mph':>9}{'rain in/h':>11}{'snow in/h':>11}")
        for r in results:
            arrival = r.arrival_time.strftime("%m-%d %H:%M")
            if r.unavailable_reason:
                self.stdout.write(f"{r.checkpoint_id:<18}{arrival:<18}UNAVAILABLE: {r.unavailable_reason}")
            else:
                hour = r.forecast_time.strftime("%m-%d %H:%M")
                self.stdout.write(
                    f"{r.checkpoint_id:<18}{arrival:<18}{hour:<18}{r.wind_mph:>9.2f}{r.rain_inches_per_hour:>11.3f}{r.snow_inches_per_hour:>11.3f}"
                )
        self.stdout.write(self.style.SUCCESS("Open-Meteo responded and was parsed successfully."))
