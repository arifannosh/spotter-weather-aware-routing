from datetime import UTC, datetime, timedelta

import pytest

from apps.core.geo import Coordinates
from apps.routing.domain import GeocodedLocation
from apps.routing.errors import RouteNotFoundError, SameLocationError
from apps.routing.services.google_routes_service import parse_route
from apps.routing.services.route_planner_service import MAX_ROUTES, RoutePlannerService
from tests.helpers import route_payload

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
CHICAGO = Coordinates(41.8781, -87.6298)
DENVER = Coordinates(39.7392, -104.9903)


class FakeGeocoder:
    def __init__(self, places=None):
        self.places = places or {"origin": CHICAGO, "destination": DENVER}
        self.calls: list[tuple[str, str]] = []

    def geocode(self, query, *, field="location"):
        self.calls.append((field, query))
        return GeocodedLocation(
            query=query, formatted_address=f"{query}, USA", coordinates=self.places[field], partial_match=False
        )


class FakeRoutes:
    def __init__(self, routes=None, error=None):
        self.routes = routes or []
        self.error = error
        self.calls: list[tuple] = []

    def compute_routes(self, origin, destination, departure_time):
        self.calls.append((origin, destination, departure_time))
        if self.error:
            raise self.error
        return self.routes


def routes_of(count, *, miles=300.0, hours=5.0):
    """``count`` genuinely different routes (distinct geometry), as the provider would return them."""
    return [
        parse_route(route_payload(miles=miles + 10 * i, hours=hours + 0.2 * i, lng=-100.0 - 0.3 * i, description=f"via R{i}"))
        for i in range(count)
    ]


def plan(routes_provider, *, departure=NOW + timedelta(hours=3), interval=25, geocoder=None):
    planner = RoutePlannerService(geocoder or FakeGeocoder(), routes_provider)
    return planner.plan(
        origin_query="Chicago",
        destination_query="Denver",
        departure_time=departure,
        checkpoint_interval_miles=interval,
        now=NOW,
    )


# --- Fewer-than-three (and more-than-three) route responses -----------------------------------


@pytest.mark.parametrize("returned", [1, 2, 3])
def test_returns_exactly_what_the_provider_returned_up_to_three(returned):
    result = plan(FakeRoutes(routes_of(returned)))

    assert [p.route_id for p in result.plans] == [f"route-{i}" for i in range(1, returned + 1)]
    assert len(result.plans) == returned


@pytest.mark.parametrize("returned", [1, 2])
def test_fewer_than_three_routes_adds_an_honest_notice_and_fabricates_nothing(returned):
    result = plan(FakeRoutes(routes_of(returned)))

    assert result.requested_route_count == MAX_ROUTES
    assert len(result.plans) == returned
    assert any(f"returned {returned} distinct route option" in notice for notice in result.notices)
    assert any("No additional routes were generated" in notice for notice in result.notices)


def test_three_routes_produce_no_notices():
    assert plan(FakeRoutes(routes_of(3))).notices == ()


def test_more_than_three_routes_are_capped_with_a_notice():
    result = plan(FakeRoutes(routes_of(4)))

    assert len(result.plans) == 3
    assert any("offered 4 routes" in notice for notice in result.notices)


def test_routes_with_identical_geometry_are_reduced_to_one():
    same = routes_of(1)[0]
    other = routes_of(2)[1]

    result = plan(FakeRoutes([same, same, other]))

    assert len(result.plans) == 2
    assert any("1 duplicate route" in notice for notice in result.notices)


def test_no_route_error_from_the_provider_propagates():
    with pytest.raises(RouteNotFoundError):
        plan(FakeRoutes(error=RouteNotFoundError()))


# --- Plans & checkpoints ----------------------------------------------------------------------


def test_each_plan_carries_its_own_checkpoints_ending_at_the_destination():
    result = plan(FakeRoutes(routes_of(3, miles=300)))

    for plan_ in result.plans:
        assert plan_.checkpoints[-1].distance_from_origin_miles == pytest.approx(plan_.route.distance_m / 1609.344, abs=0.01)
        assert {c.route_id for c in plan_.checkpoints} == {plan_.route_id}
        assert plan_.checkpoints[0].distance_from_origin_miles == 25.0


def test_plan_arrival_time_is_departure_plus_route_duration():
    departure = NOW + timedelta(hours=3)

    result = plan(FakeRoutes(routes_of(1, miles=300, hours=5)), departure=departure)

    assert result.plans[0].arrival_time == departure + timedelta(hours=5)
    assert result.plans[0].checkpoints[-1].arrival_time == result.plans[0].arrival_time


def test_checkpoint_interval_is_respected():
    result = plan(FakeRoutes(routes_of(1, miles=100)), interval=50)

    assert [c.distance_from_origin_miles for c in result.plans[0].checkpoints] == [50.0, 100.0]


def test_origin_and_destination_are_geocoded_with_their_field_names():
    geocoder = FakeGeocoder()

    result = plan(FakeRoutes(routes_of(1)), geocoder=geocoder)

    assert geocoder.calls == [("origin", "Chicago"), ("destination", "Denver")]
    assert result.origin.formatted_address == "Chicago, USA"
    assert result.destination.coordinates == DENVER


# --- Departure time handling ------------------------------------------------------------------------


def test_a_future_departure_is_passed_to_the_provider_and_used_for_arrival_times():
    departure = NOW + timedelta(days=2)
    provider = FakeRoutes(routes_of(1))

    result = plan(provider, departure=departure)

    assert provider.calls[0][2] == departure
    assert result.departure_time == departure


@pytest.mark.parametrize("offset", [timedelta(0), timedelta(minutes=1), timedelta(minutes=-3)], ids=["now", "1min", "past"])
def test_a_departure_that_is_now_or_already_passed_means_depart_now(offset):
    provider = FakeRoutes(routes_of(1))

    result = plan(provider, departure=NOW + offset)

    assert provider.calls[0][2] is None  # provider rejects past times; "now" is its default
    assert result.departure_time == max(NOW, NOW + offset)


# --- Guard rails -----------------------------------------------------------------------------------------


def test_identical_origin_and_destination_is_rejected_before_calling_the_routes_api():
    geocoder = FakeGeocoder({"origin": CHICAGO, "destination": Coordinates(41.8782, -87.6299)})
    provider = FakeRoutes(routes_of(1))

    with pytest.raises(SameLocationError):
        plan(provider, geocoder=geocoder)

    assert provider.calls == []


# --- Provider notices (limits of the chosen provider, e.g. OpenRouteService has no traffic) ---------


def plan_with_notices(routes_provider, provider_notices):
    planner = RoutePlannerService(FakeGeocoder(), routes_provider, provider_notices=provider_notices)
    return planner.plan(
        origin_query="Chicago",
        destination_query="Denver",
        departure_time=NOW + timedelta(hours=3),
        checkpoint_interval_miles=25,
        now=NOW,
    )


def test_provider_notices_are_added_even_when_three_routes_came_back():
    result = plan_with_notices(FakeRoutes(routes_of(3)), ("No live traffic.",))

    assert result.notices == ("No live traffic.",)


def test_provider_notices_come_after_the_planner_s_own_notices():
    result = plan_with_notices(FakeRoutes(routes_of(1)), ("No live traffic.", "Second limit."))

    assert len(result.notices) == 3
    assert "returned 1 distinct route option" in result.notices[0]
    assert result.notices[1:] == ("No live traffic.", "Second limit.")


def test_no_provider_notices_by_default():
    assert plan(FakeRoutes(routes_of(3))).notices == ()
