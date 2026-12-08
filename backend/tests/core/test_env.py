import pytest
from django.core.exceptions import ImproperlyConfigured

from config import env

VAR = "TEST_ENV_HELPER_VALUE"


@pytest.fixture(autouse=True)
def _clean_variable(monkeypatch):
    monkeypatch.delenv(VAR, raising=False)


def test_get_str_returns_default_when_unset():
    assert env.get_str(VAR, "fallback") == "fallback"


def test_get_str_strips_whitespace(monkeypatch):
    monkeypatch.setenv(VAR, "  value  ")

    assert env.get_str(VAR) == "value"


def test_require_str_raises_with_actionable_message_when_missing():
    with pytest.raises(ImproperlyConfigured, match=VAR):
        env.require_str(VAR)


def test_require_str_rejects_blank_value(monkeypatch):
    monkeypatch.setenv(VAR, "   ")

    with pytest.raises(ImproperlyConfigured):
        env.require_str(VAR)


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", "Yes", "on"])
def test_get_bool_accepts_truthy_values(monkeypatch, raw):
    monkeypatch.setenv(VAR, raw)

    assert env.get_bool(VAR) is True


@pytest.mark.parametrize("raw", ["0", "false", "No", "off", ""])
def test_get_bool_accepts_falsy_values(monkeypatch, raw):
    monkeypatch.setenv(VAR, raw)

    assert env.get_bool(VAR, default=True) is False


def test_get_bool_uses_default_when_unset():
    assert env.get_bool(VAR, default=True) is True
    assert env.get_bool(VAR) is False


def test_get_bool_rejects_garbage(monkeypatch):
    monkeypatch.setenv(VAR, "maybe")

    with pytest.raises(ImproperlyConfigured, match="boolean"):
        env.get_bool(VAR)


def test_get_positive_float_uses_default_when_unset_or_blank(monkeypatch):
    assert env.get_positive_float(VAR, 10.0) == 10.0

    monkeypatch.setenv(VAR, "  ")
    assert env.get_positive_float(VAR, 10.0) == 10.0


def test_get_positive_float_parses_a_number(monkeypatch):
    monkeypatch.setenv(VAR, "2.5")

    assert env.get_positive_float(VAR, 10.0) == 2.5


@pytest.mark.parametrize("raw", ["abc", "0", "-1", "nan"])
def test_get_positive_float_rejects_bad_values(monkeypatch, raw):
    monkeypatch.setenv(VAR, raw)

    with pytest.raises(ImproperlyConfigured, match=VAR):
        env.get_positive_float(VAR, 10.0)


def test_get_list_splits_and_trims(monkeypatch):
    monkeypatch.setenv(VAR, " a , b,, c ")

    assert env.get_list(VAR) == ["a", "b", "c"]


def test_get_list_uses_default_only_when_unset(monkeypatch):
    assert env.get_list(VAR, default=["x"]) == ["x"]

    monkeypatch.setenv(VAR, "")
    assert env.get_list(VAR, default=["x"]) == []  # an explicit empty value means "none"


CHOICES = ("google", "openrouteservice")


def test_get_choice_uses_the_default_when_unset_or_blank(monkeypatch):
    assert env.get_choice(VAR, CHOICES, "google") == "google"

    monkeypatch.setenv(VAR, "  ")
    assert env.get_choice(VAR, CHOICES, "google") == "google"


def test_get_choice_accepts_a_listed_value_in_any_case(monkeypatch):
    monkeypatch.setenv(VAR, " OpenRouteService ")

    assert env.get_choice(VAR, CHOICES, "google") == "openrouteservice"


@pytest.mark.parametrize("raw", ["openroute", "bing", "google,openrouteservice"])
def test_get_choice_rejects_anything_else_instead_of_falling_back(monkeypatch, raw):
    monkeypatch.setenv(VAR, raw)

    with pytest.raises(ImproperlyConfigured, match=VAR) as caught:
        env.get_choice(VAR, CHOICES, "google")

    assert "google, openrouteservice" in str(caught.value)
