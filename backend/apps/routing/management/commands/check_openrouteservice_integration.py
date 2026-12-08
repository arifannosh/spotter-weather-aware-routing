"""Live smoke test of the OpenRouteService integration, using the key in your environment.

Run this once after adding OPENROUTESERVICE_API_KEY to backend/.env. It makes ONE geocode call per
address and ONE directions call (two if the first is refused for asking for alternatives on a long
trip), then prints a summary. It never prints the API key.

    python manage.py check_openrouteservice_integration
    python manage.py check_openrouteservice_integration --origin "Chicago, IL" --destination "Joliet, IL"

The default trip is longer than 100 km, so a single route is expected. The Joliet example is shorter, so
OpenRouteService is asked for three. This command always checks OpenRouteService, whatever
``ROUTING_PROVIDER`` says.
"""

from django.core.management.base import BaseCommand

from apps.routing.dependencies import build_openrouteservice_route_planner
from apps.routing.management.integration_report import run_integration_check


class Command(BaseCommand):
    help = "Call the real OpenRouteService geocoding and directions APIs once and summarise the result."

    def add_arguments(self, parser):
        parser.add_argument("--origin", default="Chicago, IL")
        parser.add_argument("--destination", default="Indianapolis, IN")
        parser.add_argument("--interval", type=int, choices=(10, 25, 50), default=25)

    def handle(self, *args, **options):
        run_integration_check(
            self,
            build_openrouteservice_route_planner,
            origin=options["origin"],
            destination=options["destination"],
            interval=options["interval"],
            success_message="OpenRouteService responded and was parsed successfully.",
        )
