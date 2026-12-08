"""The forecast timeline: the same trip, leaving 0 to 48 hours later.

The weather provider is replaced by a function of (place, arrival time), so each test can put a storm at
a chosen place and hour and watch which departure shifts it touches.
"""

from datetime import UTC, datetime, timedelta

import pytest

from apps.core.exceptions import UpstreamTimeoutError
from apps.core.geo import Coordinates
from apps.recommendations.domain import RecommendationStatus, RouteStatus, TimelineCheckpoint, TimelineRoute
from apps.recommendations.services.forecast_timeline_service import ForecastTimelineService
from apps.recommendations.services.trip_analysis_service import TripAnalysisService
from apps.risk.domain import RiskLevel
from apps.weather.domain import CheckpointWeather, UnavailableReason, WeatherStatus
from tests.recommendations.test_trip_analysis_service import FakePlanner, make_alternatives, make_plan

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
DEPARTURE = NOW + timedelta(hours=3)
CALM_MPH = 5.0
STORM_MPH = 62.0  # No Travel for any load


def hours(n: float) -> timedelta:
    return timedelta(hours=n)


def weather_for(checkpoint_id, arrival, *, wind=CALM_MPH, rain=0.0, snow=0.0):
    return CheckpointWeather(
        checkpoint_id, arrival, WeatherStatus.AVAILABLE, forecast_time=arrival,
        wind_mph=wind, rain_inches_per_hour=rain, snow_inches_per_hour=snow,
    )  # fmt: skip


def no_forecast(checkpoint_id, arrival):
    return CheckpointWeather(
        checkpoint_id, arrival, WeatherStatus.UNAVAILABLE, unavailable_reason=UnavailableReason.BEYOND_FORECAST_HORIZON
    )


class FakeWeather:
    """``weather(coordinates, arrival)`` returns the wind in mph, or None for "no forecast"."""

    def __init__(self, wind=lambda coordinates, arrival: CALM_MPH, error=None):
        self.wind, self.error, self.calls = wind, error, []

    def get_weather(self, requests, now=None):
        self.calls.append((list(requests), now))
        if self.error:
            raise self.error
        results = []
        for r in requests:
            wind = self.wind(r.coordinates, r.arrival_time)
            results.append(no_forecast(r.checkpoint_id, r.arrival_time) if wind is None else weather_for(r.checkpoint_id, r.arrival_time, wind=wind))
        return results


def timeline_route(number: int, distances=(25.0, 50.0, 75.0, 100.0), *, lng=-100.0, duration_s=18_000.0) -> TimelineRoute:
    route_id = f"route-{number}"
    checkpoints = tuple(
        TimelineCheckpoint(
            checkpoint_id=f"{route_id}-cp-{i}",
            coordinates=Coordinates(30.0 + d / 69.0, lng),
            distance_from_origin_miles=d,
            arrival_time=DEPARTURE + timedelta(minutes=18 * d / 5),
        )
        for i, d in enumerate(distances, start=1)
    )
    return TimelineRoute(route_id, f"Route {number}", duration_s, checkpoints[-1].arrival_time, checkpoints)


def storm_on(lng: float, start: datetime, end: datetime, wind=STORM_MPH):
    """A fake wind: ``wind`` mph for places near ``lng`` while ``start <= arrival < end``, calm elsewhere."""

    def fn(coordinates: Coordinates, arrival: datetime):
        return wind if abs(coordinates.longitude - lng) < 0.01 and start <= arrival < end else CALM_MPH

    return fn


def build(routes, provider, *, load=20_000.0, max_offset=48, now=NOW):
    return ForecastTimelineService(provider).build(routes, load, max_offset_hours=max_offset, now=now)


def step_of(timeline, offset):
    return timeline.steps[offset]


def route_of(step, route_id):
    return next(r for r in step.routes if r.route.route_id == route_id)


# --- Shape of the timeline ----------------------------------------------------------------------------------------------


def test_there_is_one_step_per_hour_from_zero_to_the_maximum():
    timeline = build([timeline_route(1)], FakeWeather())

    assert [s.offset_hours for s in timeline.steps] == list(range(49))


def test_a_maximum_of_zero_gives_just_the_original_departure():
    timeline = build([timeline_route(1)], FakeWeather(), max_offset=0)

    assert [s.offset_hours for s in timeline.steps] == [0]


@pytest.mark.parametrize("bad", [-1, 49, 100])
def test_an_offset_range_outside_zero_to_48_is_refused(bad):
    with pytest.raises(ValueError, match="between 0 and 48"):
        build([timeline_route(1)], FakeWeather(), max_offset=bad)


def test_the_load_weight_is_kept():
    assert build([timeline_route(1)], FakeWeather(), load=35_000.0, max_offset=1).load_weight_lb == 35_000.0


# --- How the forecast is requested --------------------------------------------------------------------------------------


def test_every_checkpoint_at_every_shift_is_forecast_in_one_provider_call():
    routes = [timeline_route(1), timeline_route(2, (30.0, 60.0), lng=-100.4)]
    provider = FakeWeather()

    build(routes, provider, max_offset=6)

    assert len(provider.calls) == 1
    requests, now = provider.calls[0]
    assert len(requests) == (4 + 2) * 7
    assert now == NOW


def test_each_request_is_the_checkpoint_at_its_original_arrival_plus_the_shift():
    route = timeline_route(1)
    provider = FakeWeather()

    build([route], provider, max_offset=3)

    requests, _ = provider.calls[0]
    by_id = {r.checkpoint_id: r for r in requests}
    for offset in range(4):
        for cp in route.checkpoints:
            request = by_id[f"{cp.checkpoint_id}@+{offset}h"]
            assert request.arrival_time == cp.arrival_time + hours(offset)
            assert request.coordinates == cp.coordinates


def test_a_failing_provider_is_not_hidden():
    with pytest.raises(UpstreamTimeoutError):
        build([timeline_route(1)], FakeWeather(error=UpstreamTimeoutError("Open-Meteo")), max_offset=1)


def test_a_provider_that_returns_too_few_answers_is_an_error_not_a_guess():
    class Short(FakeWeather):
        def get_weather(self, requests, now=None):
            return super().get_weather(requests, now)[:-1]

    with pytest.raises(ValueError, match="results for"):
        build([timeline_route(1)], Short(), max_offset=1)


# --- What is shifted and what is not -------------------------------------------------------------------------------------


def test_arrival_times_move_with_the_shift_and_everything_else_stays():
    route = timeline_route(1)

    timeline = build([route], FakeWeather(), max_offset=6)

    for step in timeline.steps:
        shifted = route_of(step, "route-1")
        assert shifted.route is route  # distances, durations and ids are exactly as supplied
        assert shifted.arrival_time == route.arrival_time + hours(step.offset_hours)
        assert [w.arrival_time for w in shifted.weather] == [cp.arrival_time + hours(step.offset_hours) for cp in route.checkpoints]
        assert shifted.risk.summary.duration_seconds == route.duration_seconds
        assert [c.distance_from_origin_miles for c in shifted.risk.checkpoints] == [25.0, 50.0, 75.0, 100.0]


def test_the_original_departure_is_step_zero_and_matches_the_trip_analysis_exactly():
    plans = [make_plan(1), make_plan(2, (30.0, 60.0, 90.0), lng=-100.4, duration_s=19_000.0)]
    wind = storm_on(-100.4, DEPARTURE, DEPARTURE + hours(3))  # route 2 meets a storm on the original departure
    analysis = TripAnalysisService(FakePlanner(make_alternatives(*plans)), FakeWeather(wind)).analyze(
        origin_query="A", destination_query="B", departure_time=DEPARTURE, checkpoint_interval_miles=25,
        load_weight_lb=20_000.0, now=NOW,
    )  # fmt: skip
    routes = [
        TimelineRoute(
            p.route_id, p.name, p.route.duration_s, p.arrival_time,
            tuple(TimelineCheckpoint(c.checkpoint_id, c.coordinates, c.distance_from_origin_miles, c.arrival_time) for c in p.checkpoints),
        )
        for p in plans
    ]  # fmt: skip

    timeline = build(routes, FakeWeather(wind), load=20_000.0, max_offset=0)

    step = timeline.steps[0]
    assert step.recommendation == analysis.recommendation
    for shifted, original in zip(step.routes, analysis.routes, strict=True):
        assert shifted.risk == original.risk
        assert [w.wind_mph for w in shifted.weather] == [w.wind_mph for w in original.weather]


# --- A shifted departure meets different weather -------------------------------------------------------------------------


def test_a_storm_over_the_fast_route_changes_the_recommendation_only_for_the_shifts_it_touches():
    fast, slow = timeline_route(1, lng=-100.0), timeline_route(2, lng=-100.3, duration_s=21_600.0)
    # Route 1's last checkpoint is due at DEPARTURE + 6 h, so a 30 minute storm at +7 h hits it at shift 1 only.
    storm = storm_on(-100.0, DEPARTURE + hours(7), DEPARTURE + hours(7.5))

    timeline = build([fast, slow], FakeWeather(storm), max_offset=3)

    recommended = [s.recommendation.recommended_route_id for s in timeline.steps]
    assert recommended == ["route-1", "route-2", "route-1", "route-1"]
    hit = step_of(timeline, 1)
    assert route_of(hit, "route-1").risk.summary.has_no_travel
    assert [v.status for v in hit.recommendation.verdicts] == [RouteStatus.UNSAFE, RouteStatus.RECOMMENDED]
    assert not route_of(step_of(timeline, 0), "route-1").risk.summary.has_no_travel


def test_the_checkpoint_the_storm_reaches_is_the_one_whose_shifted_arrival_falls_inside_it():
    fast = timeline_route(1)
    storm = storm_on(-100.0, DEPARTURE + hours(7), DEPARTURE + hours(7.5))

    timeline = build([fast], FakeWeather(storm), max_offset=2)

    levels = [[c.level for c in route_of(s, "route-1").risk.checkpoints] for s in timeline.steps]
    assert levels[0] == [RiskLevel.LOW] * 4
    assert levels[1] == [RiskLevel.LOW, RiskLevel.LOW, RiskLevel.LOW, RiskLevel.NO_TRAVEL]
    assert levels[2] == [RiskLevel.LOW] * 4
    hit = route_of(step_of(timeline, 1), "route-1").weather[-1]
    assert hit.arrival_time == fast.checkpoints[-1].arrival_time + hours(1)
    assert hit.wind_mph == STORM_MPH


def test_a_storm_everywhere_at_one_shift_leaves_no_safe_route_for_that_shift_only():
    routes = [timeline_route(1), timeline_route(2, lng=-100.3)]

    originals = {cp.coordinates: cp.arrival_time for route in routes for cp in route.checkpoints}

    def storm_at_shift_two(coordinates, arrival):
        # Every checkpoint of both routes is stormy when shifted by exactly 2 h, and calm at any other shift.
        return STORM_MPH if arrival == originals[coordinates] + hours(2) else CALM_MPH

    timeline = build(routes, FakeWeather(storm_at_shift_two), max_offset=3)

    statuses = [s.recommendation.status for s in timeline.steps]
    assert statuses[2] == RecommendationStatus.NO_SAFE_ROUTE
    assert statuses[0] == statuses[1] == statuses[3] == RecommendationStatus.RECOMMENDED
    assert step_of(timeline, 2).recommendation.recommended_route_id is None


def test_a_heavy_load_is_judged_at_every_shift_with_the_same_wind_rules():
    route = timeline_route(1)
    gale = storm_on(-100.0, DEPARTURE, DEPARTURE + hours(100), wind=40.0)  # 40 mph: Severe only for a load over 40,000 lb

    light = build([route], FakeWeather(gale), load=30_000.0, max_offset=1)
    heavy = build([route], FakeWeather(gale), load=45_000.0, max_offset=1)

    assert {c.level for c in route_of(light.steps[1], "route-1").risk.checkpoints} == {RiskLevel.HIGH}
    assert {c.level for c in route_of(heavy.steps[1], "route-1").risk.checkpoints} == {RiskLevel.SEVERE}


# --- Forecasts that run out ----------------------------------------------------------------------------------------------


def test_shifts_beyond_the_forecast_are_unassessed_never_calm():
    route = timeline_route(1)
    cutoff = DEPARTURE + hours(8)  # the forecast ends at +8 h

    def wind(coordinates, arrival):
        return CALM_MPH if arrival <= cutoff else None

    timeline = build([route], FakeWeather(wind), max_offset=4)

    # Original arrivals are +1.5, +3, +4.5 and +6 h. A shift of 3 h puts the last checkpoint at +9 h: no forecast.
    last_at = {s.offset_hours: route_of(s, "route-1").risk.checkpoints[-1] for s in timeline.steps}
    assert last_at[2].level == RiskLevel.LOW  # +8 h is still inside
    assert last_at[3].assessed is False and last_at[3].level is None
    summary = route_of(step_of(timeline, 3), "route-1").risk.summary
    assert summary.unknown_miles > 0 and summary.weather_complete is False


def test_when_no_checkpoint_has_a_forecast_nothing_is_recommended():
    timeline = build([timeline_route(1), timeline_route(2, lng=-100.3)], FakeWeather(lambda c, a: None), max_offset=1)

    for step in timeline.steps:
        assert step.recommendation.status == RecommendationStatus.WEATHER_UNAVAILABLE
        assert step.recommendation.recommended_route_id is None
        assert all(v.status == RouteStatus.NOT_ASSESSED for v in step.recommendation.verdicts)
