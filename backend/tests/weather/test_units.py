import pytest

from apps.weather.units import cm_to_inches, kmh_to_mph, mm_to_inches


@pytest.mark.parametrize(
    "kmh,mph",
    [(0, 0), (1.609344, 1.0), (100, 62.137), (80.4672, 50.0), (88.5139, 55.0)],
)
def test_wind_kmh_to_mph(kmh, mph):
    assert kmh_to_mph(kmh) == pytest.approx(mph, abs=0.001)


@pytest.mark.parametrize("mm,inches", [(0, 0), (25.4, 1.0), (2.54, 0.1), (12.7, 0.5), (3.2, 0.126)])
def test_rain_mm_to_inches(mm, inches):
    assert mm_to_inches(mm) == pytest.approx(inches, abs=0.001)


@pytest.mark.parametrize("cm,inches", [(0, 0), (2.54, 1.0), (1.27, 0.5), (7.62, 3.0), (3.71, 1.461)])
def test_snow_cm_to_inches(cm, inches):
    assert cm_to_inches(cm) == pytest.approx(inches, abs=0.001)


def test_results_are_rounded_to_three_decimals_once():
    assert kmh_to_mph(10) == 6.214
    assert mm_to_inches(1) == 0.039
    assert cm_to_inches(1) == 0.394


# Rounding to 3 decimals makes the value we return equal the value that will be classified, so what a
# dispatcher reads is what the risk engine used. It is only safe if rounding can never move a reading
# across a risk threshold. Open-Meteo reports 0.1 km/h, 0.1 mm and (conservatively assumed) 0.01 cm
# steps, so we check every value on those grids against the thresholds from the project brief.
WIND_THRESHOLDS_MPH = (25, 35, 45, 55)
RAIN_THRESHOLDS_IN = (0.10, 0.25, 0.50, 1.00)
SNOW_THRESHOLDS_IN = (0.5, 1.0, 2.0, 3.0)


def _rounding_flips(step_decimals, upper, exact, rounded, thresholds):
    flips = []
    for i in range(int(upper * 10**step_decimals) + 1):
        value = i / 10**step_decimals
        for threshold in thresholds:
            if (exact(value) < threshold) != (rounded(value) < threshold):
                flips.append((value, threshold))
    return flips


def test_rounding_never_moves_a_provider_wind_value_across_a_threshold():
    flips = _rounding_flips(1, 250, lambda v: v / 1.609344, kmh_to_mph, WIND_THRESHOLDS_MPH)
    assert flips == []


def test_rounding_never_moves_a_provider_rain_value_across_a_threshold():
    flips = _rounding_flips(1, 80, lambda v: v / 25.4, mm_to_inches, RAIN_THRESHOLDS_IN)
    assert flips == []


def test_rounding_never_moves_a_provider_snow_value_across_a_threshold():
    flips = _rounding_flips(2, 20, lambda v: v / 2.54, cm_to_inches, SNOW_THRESHOLDS_IN)
    assert flips == []


def test_rounding_never_moves_a_value_across_the_inclusive_upper_edges():
    """Rain of exactly 1.00 in/h and snow of exactly 3.0 in/h are still Severe; only MORE is No Travel.

    That makes the comparison "at or below", the opposite of the lower edges above. The reference uses
    exact decimal arithmetic so float noise in the division cannot hide a flip.
    """
    from decimal import Decimal

    def flips(step_decimals, upper, divisor, convert, edge):
        found = []
        for i in range(int(upper * 10**step_decimals) + 1):
            value = Decimal(i) / Decimal(10**step_decimals)
            exact_at_or_below = value / Decimal(divisor) <= Decimal(str(edge))
            if exact_at_or_below != (convert(float(value)) <= edge):
                found.append(float(value))
        return found

    assert flips(1, 80, "25.4", mm_to_inches, 1.00) == []  # rain: mm on a 0.1 grid
    assert flips(2, 20, "2.54", cm_to_inches, 3.0) == []  # snow: cm on a 0.01 grid


def test_a_value_exactly_on_a_threshold_converts_to_exactly_that_threshold():
    assert mm_to_inches(2.54) == 0.1
    assert mm_to_inches(25.4) == 1.0
    assert cm_to_inches(1.27) == 0.5
    assert kmh_to_mph(40.2336) == 25.0
