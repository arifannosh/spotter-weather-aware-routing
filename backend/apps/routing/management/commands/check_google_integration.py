"""Live smoke test of the Google integrations, using the keys in your environment.

Run this once after adding your key to backend/.env. It makes ONE geocode call per address and
ONE Routes call, then prints a summary. It never prints the API keys.

    python manage.py check_google_integration
    python manage.py check_google_integration --origin "Chicago, IL" --destination "Denver, CO"

This command always checks Google, whatever ``ROUTING_PROVIDER`` says.
"""

from django.core.management.base import BaseCommand

from apps.routing.dependencies import build_google_route_planner
from apps.routing.management.integration_report import run_integration_check


class Command(BaseCommand):
    help = "Call the real Google Geocoding and Routes APIs once and summarise the result."

    def add_arguments(self, parser):
        parser.add_argument("--origin", default="Chicago, IL")
        parser.add_argument("--destination", default="Indianapolis, IN")
        parser.add_argument("--interval", type=int, choices=(10, 25, 50), default=25)

    def handle(self, *args, **options):
        run_integration_check(
            self,
            build_google_route_planner,
            origin=options["origin"],
            destination=options["destination"],
            interval=options["interval"],
            success_message="Google integration responded and was parsed successfully.",
        )
