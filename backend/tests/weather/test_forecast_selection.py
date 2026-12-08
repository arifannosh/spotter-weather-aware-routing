import pytest

from apps.weather.domain import UnavailableReason
from apps.weather.services.weather_checkpoint_service import select_forecast_hour

HOUR = 3600
START = 1_800_000_000  # an arbitrary epoch aligned to an hour
TIMES = [START + HOUR * i for i in range(24)]


def at(hours: float) -> float:
    return START + HOUR * hours


def test_an_arrival_exactly_on_an_hour_selects_that_hour():
    assert select_forecast_hour(TIMES, at(5)) == (5, None)


@pytest.mark.parametrize("hours,expected", [(5.1, 5), (5.49, 5), (5.51, 6), (5.9, 6)])
def test_the_closest_hour_wins(hours, expected):
    assert select_forecast_hour(TIMES, at(hours)) == (expected, None)


def test_an_exact_tie_goes_to_the_later_hour():
    # Hourly totals cover the hour ENDING at the timestamp, so :30 belongs to the later hour.
    assert select_forecast_hour(TIMES, at(5.5)) == (6, None)


def test_the_first_and_last_hours_are_selectable():
    assert select_forecast_hour(TIMES, at(0)) == (0, None)
    assert select_forecast_hour(TIMES, at(23)) == (23, None)


def test_just_within_half_an_hour_of_the_edges_is_still_covered():
    assert select_forecast_hour(TIMES, at(23.5)) == (23, None)
    assert select_forecast_hour(TIMES, at(-0.5)) == (0, None)


def test_after_the_last_hour_is_beyond_the_horizon_not_clamped_to_the_last_value():
    index, reason = select_forecast_hour(TIMES, at(23.51))

    assert index is None
    assert reason == UnavailableReason.BEYOND_FORECAST_HORIZON


def test_before_the_first_hour_is_before_the_window():
    index, reason = select_forecast_hour(TIMES, at(-0.51))

    assert index is None
    assert reason == UnavailableReason.BEFORE_FORECAST_WINDOW


def test_a_far_future_arrival_is_beyond_the_horizon():
    assert select_forecast_hour(TIMES, at(24 * 20))[1] == UnavailableReason.BEYOND_FORECAST_HORIZON


def test_an_empty_series_is_missing_data():
    assert select_forecast_hour([], at(1)) == (None, UnavailableReason.MISSING_DATA)


def test_a_single_hour_series():
    assert select_forecast_hour([START], at(0.2)) == (0, None)
    assert select_forecast_hour([START], at(2))[1] == UnavailableReason.BEYOND_FORECAST_HORIZON
