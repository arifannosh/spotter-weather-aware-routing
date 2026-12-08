from datetime import UTC, datetime, timedelta

import pytest

from apps.core.exceptions import UpstreamRateLimitError, UpstreamTimeoutError
from apps.core.geo import Coordinates
from apps.recommendations.domain import RecommendationStatus, RouteStatus
from apps.recommendations.services.trip_analysis_service import TripAnalysisService
from apps.risk.domain import RiskLevel
from apps.routing.domain import Checkpoint, EtaMethod, GeocodedLocation, Route, RouteAlternatives, RoutePlan
from apps.routing.errors import LocationNotFoundError
from apps.weather.domain import CheckpointWeather, UnavailableReason, WeatherStatus

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
DEPARTURE = NOW + timedelta(hours=3)


def make_plan(number: int, distances=(25.0, 50.0, 75.0, 100.0), *, duration_s=18_000.0, lng=-100.0) -> RoutePlan:
    route_id = f"route-{number}"
    checkpoints = tuple(
        Checkpoint(
            checkpoint_id=f"{route_id}-cp-{i}",
            route_id=route_id,
            coordinates=Coordinates(30.0 + d / 69.0, lng),
            distance_from_origin_miles=d,
            distance_to_next_miles=None if i == len(distances) else distances[i] - d,
            arrival_time=DEPARTURE + timedelta(minutes=18 * d / 5),
        )
        for i, d in enumerate(distances, start=1)
    )
    route = Route(
        labels=(), description=None, distance_m=distances[-1] * 1609.344, duration_s=duration_s,
        encoded_polyline=f"poly-{number}", path=(), legs=(),
    )  # fmt: skip
    return RoutePlan(route_id, f"Route {number}", route, EtaMethod.STEPS, checkpoints[-1].arrival_time, checkpoints)


def make_alternatives(*plans: RoutePlan) -> RouteAlternatives:
    place = GeocodedLocation("q", "Somewhere, USA", Coordinates(30.0, -100.0), False)
    return RouteAlternatives(place, place, DEPARTURE, 25, 3, tuple(plans), ())


class FakePlanner:
    def __init__(self, alternatives=None, error=None):
        self.alternatives, self.error, self.calls = alternatives, error, []

    def plan(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.alternatives


class FakeWeather:
    """Answers each request from ``by_checkpoint``; anything not listed gets calm weather."""

    def __init__(self, by_checkpoint=None, error=None):
        self.by_checkpoint, self.error, self.calls = by_checkpoint or {}, error, []

    def get_weather(self, requests, now=None):
        self.calls.append((list(requests), now))
        if self.error:
            raise self.error
        return [self.by_checkpoint.get(r.checkpoint_id) or calm(r.checkpoint_id, r.arrival_time) for r in requests]


def calm(checkpoint_id, arrival_time):
    return weather(checkpoint_id, arrival_time, wind=5.0)


def weather(checkpoint_id, arrival_time, *, wind, rain=0.0, snow=0.0):
    return CheckpointWeather(
        checkpoint_id, arrival_time, WeatherStatus.AVAILABLE, forecast_time=arrival_time,
        wind_mph=wind, rain_inches_per_hour=rain, snow_inches_per_hour=snow,
    )  # fmt: skip


def missing(checkpoint_id, arrival_time, reason=UnavailableReason.BEYOND_FORECAST_HORIZON):
    return CheckpointWeather(checkpoint_id, arrival_time, WeatherStatus.UNAVAILABLE, unavailable_reason=reason)


def analyze(planner, weather_provider, *, load=20_000.0, now=NOW):
    service = TripAnalysisService(planner, weather_provider)
    return service.analyze(
        origin_query="Chicago, IL",
        destination_query="Denver, CO",
        departure_time=DEPARTURE,
        checkpoint_interval_miles=25,
        load_weight_lb=load,
        now=now,
    )


# --- How the pieces are called -----------------------------------------------------------------------------------------


def test_the_planner_receives_the_trip_inputs_and_the_shared_clock():
    planner, provider = FakePlanner(make_alternatives(make_plan(1))), FakeWeather()

    analyze(planner, provider)

    assert planner.calls == [
        {
            "origin_query": "Chicago, IL",
            "destination_query": "Denver, CO",
            "departure_time": DEPARTURE,
            "checkpoint_interval_miles": 25,
            "now": NOW,
        }
    ]


def test_weather_is_fetched_once_for_every_checkpoint_of_every_route_at_its_own_arrival_time():
    plans = [make_plan(1), make_plan(2, (30.0, 60.0), lng=-100.4)]
    planner, provider = FakePlanner(make_alternatives(*plans)), FakeWeather()

    analyze(planner, provider)

    assert len(provider.calls) == 1
    requests, now = provider.calls[0]
    assert now == NOW
    expected = [(cp.checkpoint_id, cp.coordinates, cp.arrival_time) for plan in plans for cp in plan.checkpoints]
    assert [(r.checkpoint_id, r.coordinates, r.arrival_time) for r in requests] == expected
    assert len(requests) == 6


def test_the_clock_is_read_once_when_none_is_given(monkeypatch):
    readings = iter([NOW, NOW + timedelta(minutes=5)])
    monkeypatch.setattr("apps.recommendations.services.trip_analysis_service.timezone.now", lambda: next(readings))
    planner, provider = FakePlanner(make_alternatives(make_plan(1))), FakeWeather()

    TripAnalysisService(planner, provider).analyze(
        origin_query="a", destination_query="b", departure_time=DEPARTURE, checkpoint_interval_miles=25, load_weight_lb=0
    )

    assert planner.calls[0]["now"] == provider.calls[0][1] == NOW


# --- Risk is built from the forecast and the load ---------------------------------------------------------------------


def test_each_checkpoint_is_scored_from_its_own_forecast():
    plan = make_plan(1)
    cps = plan.checkpoints
    provider = FakeWeather(
        {
            cps[1].checkpoint_id: weather(cps[1].checkpoint_id, cps[1].arrival_time, wind=30),  # Moderate
            cps[2].checkpoint_id: weather(cps[2].checkpoint_id, cps[2].arrival_time, wind=5, snow=2.5),  # Severe
        }
    )

    result = analyze(FakePlanner(make_alternatives(plan)), provider)

    (route,) = result.routes
    assert [c.level for c in route.risk.checkpoints] == [RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.SEVERE, RiskLevel.LOW]
    assert route.risk.summary.miles_by_level[RiskLevel.SEVERE] == 25.0
    assert [w.checkpoint_id for w in route.weather] == [c.checkpoint_id for c in cps]


def test_the_load_weight_is_applied():
    plan = make_plan(1, (50.0, 100.0))
    provider = FakeWeather({c.checkpoint_id: weather(c.checkpoint_id, c.arrival_time, wind=40) for c in plan.checkpoints})

    light = analyze(FakePlanner(make_alternatives(plan)), provider, load=20_000).routes[0].risk.summary
    heavy = analyze(FakePlanner(make_alternatives(plan)), provider, load=45_000).routes[0].risk.summary

    assert (light.miles_by_level[RiskLevel.HIGH], light.miles_by_level[RiskLevel.SEVERE]) == (100.0, 0.0)
    assert (heavy.miles_by_level[RiskLevel.HIGH], heavy.miles_by_level[RiskLevel.SEVERE]) == (0.0, 100.0)


def test_the_route_duration_comes_from_the_route_not_from_the_checkpoints():
    result = analyze(FakePlanner(make_alternatives(make_plan(1, duration_s=12_345.0))), FakeWeather())

    assert result.routes[0].risk.summary.duration_seconds == 12_345.0


@pytest.mark.parametrize(
    "reason,phrase",
    [
        (UnavailableReason.BEYOND_FORECAST_HORIZON, "beyond the forecast range"),
        (UnavailableReason.BEFORE_FORECAST_WINDOW, "before the forecast data starts"),
        (UnavailableReason.MISSING_DATA, "missing values"),
    ],
)
def test_a_missing_forecast_is_unassessed_unknown_and_explained(reason, phrase):
    plan = make_plan(1)
    gap = plan.checkpoints[3]
    provider = FakeWeather({gap.checkpoint_id: missing(gap.checkpoint_id, gap.arrival_time, reason)})

    route = analyze(FakePlanner(make_alternatives(plan)), provider).routes[0]

    last = route.risk.checkpoints[3]
    assert last.assessed is False and last.level is None
    assert "not assessed" in last.explanation and phrase in last.explanation
    assert route.risk.summary.unknown_miles == 12.5 and route.risk.summary.weather_complete is False
    assert route.weather[3].status == WeatherStatus.UNAVAILABLE


# --- The recommendation uses the analysed routes ---------------------------------------------------------------------


def test_a_route_with_no_travel_weather_is_excluded_and_the_other_is_recommended():
    closed, open_route = make_plan(1), make_plan(2, lng=-100.4)
    storm = closed.checkpoints[1]
    provider = FakeWeather({storm.checkpoint_id: weather(storm.checkpoint_id, storm.arrival_time, wind=70)})

    result = analyze(FakePlanner(make_alternatives(closed, open_route)), provider)

    assert result.recommendation.status == RecommendationStatus.RECOMMENDED
    assert result.recommendation.recommended_route_id == "route-2"
    assert result.recommendation.verdicts[0].status == RouteStatus.UNSAFE


def test_every_route_closed_means_no_safe_route():
    plans = [make_plan(1), make_plan(2, lng=-100.4)]
    storm = {p.checkpoints[0].checkpoint_id: weather(p.checkpoints[0].checkpoint_id, p.checkpoints[0].arrival_time, wind=60) for p in plans}

    result = analyze(FakePlanner(make_alternatives(*plans)), FakeWeather(storm))

    assert result.recommendation.status == RecommendationStatus.NO_SAFE_ROUTE
    assert result.recommendation.recommended_route_id is None


def test_no_forecast_for_any_route_means_nothing_is_recommended():
    plans = [make_plan(1), make_plan(2, lng=-100.4)]
    gone = {c.checkpoint_id: missing(c.checkpoint_id, c.arrival_time) for p in plans for c in p.checkpoints}

    result = analyze(FakePlanner(make_alternatives(*plans)), FakeWeather(gone))

    assert result.recommendation.status == RecommendationStatus.WEATHER_UNAVAILABLE
    assert result.recommendation.recommended_route_id is None
    assert all(r.risk.summary.average_risk is None for r in result.routes)


def test_the_load_weight_is_kept_on_the_result():
    assert analyze(FakePlanner(make_alternatives(make_plan(1))), FakeWeather(), load=33_333.0).load_weight_lb == 33_333.0


# --- Failures are not papered over -----------------------------------------------------------------------------------


@pytest.mark.parametrize("error", [UpstreamTimeoutError(), UpstreamRateLimitError()])
def test_a_weather_failure_fails_the_analysis_instead_of_guessing(error):
    with pytest.raises(type(error)):
        analyze(FakePlanner(make_alternatives(make_plan(1))), FakeWeather(error=error))


def test_a_routing_failure_stops_before_any_weather_is_requested():
    provider = FakeWeather()

    with pytest.raises(LocationNotFoundError):
        analyze(FakePlanner(error=LocationNotFoundError()), provider)

    assert provider.calls == []
