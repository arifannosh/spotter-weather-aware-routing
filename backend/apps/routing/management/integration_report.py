"""Shared body of the live provider check commands (``check_google_integration`` and friends).

Each command builds its own planner (so each stays specific to one provider) and hands it here to
run one real trip and print a summary. Nothing here prints a key.
"""

from collections.abc import Callable
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.core.exceptions import ApplicationError
from apps.routing.services.route_planner_service import RoutePlannerService


def run_integration_check(
    command: BaseCommand,
    build_planner: Callable[[], RoutePlannerService],
    *,
    origin: str,
    destination: str,
    interval: int,
    success_message: str,
) -> None:
    departure = timezone.now() + timedelta(hours=1)
    try:
        result = build_planner().plan(
            origin_query=origin,
            destination_query=destination,
            departure_time=departure,
            checkpoint_interval_miles=interval,
        )
    except ApplicationError as exc:
        raise CommandError(f"[{exc.code}] {exc.message}") from exc

    out = command.stdout
    out.write(f"Origin     : {result.origin.formatted_address} (partial match: {result.origin.partial_match})")
    out.write(f"Destination: {result.destination.formatted_address} (partial match: {result.destination.partial_match})")
    out.write(f"Routes returned: {len(result.plans)} (up to {result.requested_route_count} requested)")
    for notice in result.notices:
        out.write(f"  notice: {notice}")
    for plan in result.plans:
        miles = plan.checkpoints[-1].distance_from_origin_miles
        hours = (plan.arrival_time - result.departure_time).total_seconds() / 3600
        out.write(
            f"  {plan.route_id}: {miles:.1f} mi, {hours:.2f} h, {len(plan.checkpoints)} checkpoints, "
            f"ETA method '{plan.eta_method}', {plan.route.description or 'no road name'}"
        )
    out.write(command.style.SUCCESS(success_message))
