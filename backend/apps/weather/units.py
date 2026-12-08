"""Unit conversions from Open-Meteo's units to the units the risk rules use."""

MM_PER_INCH = 25.4
CM_PER_INCH = 2.54
KMH_PER_MPH = 1.609344

# Converted values are rounded once, here. Every later step (risk classification, display) uses the
# rounded number, so a risk label always matches the value shown beside it.
WEATHER_DECIMALS = 3


def kmh_to_mph(kmh: float) -> float:
    return round(kmh / KMH_PER_MPH, WEATHER_DECIMALS)


def mm_to_inches(mm: float) -> float:
    return round(mm / MM_PER_INCH, WEATHER_DECIMALS)


def cm_to_inches(cm: float) -> float:
    return round(cm / CM_PER_INCH, WEATHER_DECIMALS)
