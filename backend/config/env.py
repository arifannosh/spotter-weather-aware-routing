"""Typed helpers for reading configuration from environment variables.

Kept deliberately small (no third-party parsing library). Every helper fails
loudly on malformed input so a misconfigured deployment stops at startup rather
than misbehaving at request time.
"""

import os
from collections.abc import Sequence

from django.core.exceptions import ImproperlyConfigured

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off", ""})


def get_str(name: str, default: str = "") -> str:
    """Return the variable as a stripped string, or ``default`` when unset."""
    return os.environ.get(name, default).strip()


def require_str(name: str) -> str:
    """Return a mandatory variable; raise ``ImproperlyConfigured`` if unset or blank."""
    value = get_str(name)
    if not value:
        raise ImproperlyConfigured(
            f"The environment variable {name} is required. "
            "Copy backend/.env.example to backend/.env and set a value."
        )
    return value


def get_bool(name: str, default: bool = False) -> bool:
    """Parse a boolean variable (true/false, yes/no, on/off, 1/0)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ImproperlyConfigured(f"The environment variable {name} must be a boolean (true/false), got {raw!r}.")


def get_choice(name: str, choices: Sequence[str], default: str) -> str:
    """Return the variable (case-insensitive) if it is one of ``choices``; otherwise fail loudly.

    A typo such as ``ROUTING_PROVIDER=openroute`` must stop startup, not silently fall back to
    another provider.
    """
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value not in choices:
        allowed = ", ".join(choices)
        raise ImproperlyConfigured(f"The environment variable {name} must be one of: {allowed}. Got {raw!r}.")
    return value


def get_non_negative_int(name: str, default: int) -> int:
    """Parse a whole number that is zero or more (for example a duration in seconds)."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ImproperlyConfigured(f"The environment variable {name} must be a whole number, got {raw!r}.") from None
    if value < 0:
        raise ImproperlyConfigured(f"The environment variable {name} must be zero or more, got {raw!r}.")
    return value


def get_positive_float(name: str, default: float) -> float:
    """Parse a strictly positive number (e.g. a timeout in seconds)."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ImproperlyConfigured(f"The environment variable {name} must be a number, got {raw!r}.") from None
    if not value > 0:  # also rejects NaN
        raise ImproperlyConfigured(f"The environment variable {name} must be greater than zero, got {raw!r}.")
    return value


def get_list(name: str, default: Sequence[str] = ()) -> list[str]:
    """Parse a comma-separated variable into a list, ignoring blanks and surrounding spaces."""
    raw = os.environ.get(name)
    if raw is None:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]
