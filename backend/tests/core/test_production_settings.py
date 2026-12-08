"""Production configuration: the switches that matter once the API is reached over https.

``config.settings`` reads the environment when it is first imported, so the settings tests start a fresh
Python process with a controlled environment (the same way a deployment does) and read the result back.
The behaviour tests use the real middleware with the settings switched on.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]

# Every variable the settings read. Each is pinned (to empty unless a test says otherwise), so neither the
# developer's shell nor backend/.env can change the outcome: python-dotenv never overrides a variable that
# is already set.
PINNED = [
    "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS", "CORS_ALLOWED_ORIGINS", "LOG_LEVEL",
    "GOOGLE_ROUTES_API_KEY", "GOOGLE_GEOCODING_API_KEY", "OPENROUTESERVICE_API_KEY", "ROUTING_PROVIDER",
    "UPSTREAM_TIMEOUT_SECONDS", "WEATHER_CACHE_TTL_SECONDS", "DJANGO_TRUST_PROXY_SSL_HEADER",
    "DJANGO_SSL_REDIRECT", "DJANGO_HSTS_SECONDS", "RENDER_EXTERNAL_HOSTNAME",
]  # fmt: skip

PRODUCTION = {
    "DJANGO_DEBUG": "false",
    "DJANGO_ALLOWED_HOSTS": "api.example.test",
    "CORS_ALLOWED_ORIGINS": "https://app.example.test",
    "DJANGO_TRUST_PROXY_SSL_HEADER": "true",
    "DJANGO_SSL_REDIRECT": "true",
    "DJANGO_HSTS_SECONDS": "3600",
}

READ_SETTINGS = """
import json, config.settings as s
print(json.dumps({
    "debug": s.DEBUG, "hosts": s.ALLOWED_HOSTS, "cors": s.CORS_ALLOWED_ORIGINS,
    "redirect": s.SECURE_SSL_REDIRECT, "proxy_header": s.SECURE_PROXY_SSL_HEADER, "hsts": s.SECURE_HSTS_SECONDS,
    "exempt": s.SECURE_REDIRECT_EXEMPT,
}))
"""


def child_env(**overrides: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key not in PINNED}
    env.update(dict.fromkeys(PINNED, ""))
    env["DJANGO_SECRET_KEY"] = "test-only-secret-key-for-a-subprocess-not-a-real-one"
    env.update(overrides)
    return env


def run(args: list[str], **overrides: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args], cwd=BACKEND, env=child_env(**overrides), capture_output=True, text=True, timeout=120
    )


def load_settings(**overrides: str) -> dict:
    result = run(["-c", READ_SETTINGS], **overrides)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


# --- Defaults are safe for local development -----------------------------------------------------------


def test_everything_is_off_by_default_so_plain_http_development_works():
    loaded = load_settings(DJANGO_ALLOWED_HOSTS="localhost")

    assert loaded["redirect"] is False
    assert loaded["proxy_header"] is None
    assert loaded["hsts"] == 0


# --- Production values ---------------------------------------------------------------------------------


def test_production_switches_take_effect():
    loaded = load_settings(**PRODUCTION)

    assert loaded["debug"] is False
    assert loaded["redirect"] is True
    assert loaded["proxy_header"] == ["HTTP_X_FORWARDED_PROTO", "https"]
    assert loaded["hsts"] == 3600
    assert loaded["hosts"] == ["api.example.test"]
    assert loaded["cors"] == ["https://app.example.test"]


def test_redirect_without_a_trusted_proxy_header_is_refused_at_startup():
    result = run(["-c", READ_SETTINGS], **{**PRODUCTION, "DJANGO_TRUST_PROXY_SSL_HEADER": "false"})

    assert result.returncode != 0
    assert "DJANGO_TRUST_PROXY_SSL_HEADER" in result.stderr  # says how to fix it, and it would loop forever otherwise


@pytest.mark.parametrize("bad", ["abc", "-1", "1.5"])
def test_a_bad_hsts_value_stops_startup(bad):
    result = run(["-c", READ_SETTINGS], **{**PRODUCTION, "DJANGO_HSTS_SECONDS": bad})

    assert result.returncode != 0
    assert "DJANGO_HSTS_SECONDS" in result.stderr


def test_the_render_host_name_is_allowed_automatically_and_only_once():
    loaded = load_settings(**{**PRODUCTION, "RENDER_EXTERNAL_HOSTNAME": "spotter-api.onrender.test"})
    assert loaded["hosts"] == ["api.example.test", "spotter-api.onrender.test"]

    again = load_settings(
        **{**PRODUCTION, "DJANGO_ALLOWED_HOSTS": "spotter-api.onrender.test", "RENDER_EXTERNAL_HOSTNAME": "spotter-api.onrender.test"}
    )
    assert again["hosts"] == ["spotter-api.onrender.test"]


def test_no_render_variable_means_no_extra_host():
    assert load_settings(**PRODUCTION)["hosts"] == ["api.example.test"]


def test_a_blank_log_level_uses_the_default_and_a_bad_one_stops_startup():
    assert run(["-c", READ_SETTINGS], **PRODUCTION, LOG_LEVEL="").returncode == 0

    bad = run(["-c", READ_SETTINGS], **PRODUCTION, LOG_LEVEL="loud")
    assert bad.returncode != 0
    assert "LOG_LEVEL" in bad.stderr


def test_production_deploy_checks_leave_only_the_documented_notes():
    result = run(["manage.py", "check", "--deploy"], **PRODUCTION)

    assert result.returncode == 0, result.stderr
    reported = {line.split(")")[0].split("(")[-1] for line in result.stderr.splitlines() if "(security." in line}
    # All three are deliberate and explained in docs/DEPLOYMENT.md:
    #   W003  no CSRF middleware: there are no sessions, cookies or logins, so nothing could be forged.
    #   W005, W021  HSTS for subdomains and the preload list: not appropriate on a shared platform host name
    #               (preload needs a domain you own). Switch them on only for your own domain.
    assert reported == {"security.W003", "security.W005", "security.W021"}


def test_the_render_settings_add_only_the_redirect_note():
    """The settings render.yaml applies: trust the proxy header and send HSTS, but no redirect from Django.

    Render redirects http to https itself, and its documentation does not say it sends the forwarded-scheme
    header, so a Django redirect could loop forever. The one extra note, W008, is therefore deliberate.
    """
    render_like = {key: value for key, value in PRODUCTION.items() if key != "DJANGO_SSL_REDIRECT"}
    result = run(["manage.py", "check", "--deploy"], **render_like)

    assert result.returncode == 0, result.stderr
    reported = {line.split(")")[0].split("(")[-1] for line in result.stderr.splitlines() if "(security." in line}
    assert reported == {"security.W003", "security.W005", "security.W008", "security.W021"}


def test_render_yaml_does_not_turn_on_the_django_redirect():
    blueprint = (BACKEND.parent / "render.yaml").read_text(encoding="utf-8")

    assert "key: DJANGO_SSL_REDIRECT" not in blueprint
    assert "key: DJANGO_TRUST_PROXY_SSL_HEADER" in blueprint  # still needed for the HSTS header
    assert "autoDeployTrigger:" in blueprint  # "autoDeploy" is deprecated in Render's blueprint spec


# --- Behaviour of the real middleware with the switches on -----------------------------------------------


@pytest.fixture
def https_only(settings):
    settings.SECURE_SSL_REDIRECT = True
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    settings.SECURE_HSTS_SECONDS = 3600
    settings.ALLOWED_HOSTS = ["testserver"]


def test_plain_http_is_redirected_to_https(client, https_only):
    response = client.post("/api/routes/recommend/", data="{}", content_type="application/json")

    assert response.status_code == 301
    assert response["Location"].startswith("https://")


def test_a_request_the_proxy_marked_as_https_is_served(client, https_only):
    response = client.get("/api/health/", headers={"X-Forwarded-Proto": "https"})

    assert response.status_code == 200
    assert response["Strict-Transport-Security"] == "max-age=3600"


def test_the_health_probe_is_never_redirected(client, https_only):
    response = client.get("/api/health/")  # plain http, no forwarded header: how a platform probe may call

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_responses_forbid_framing_and_sniffing(client):
    response = client.get("/api/health/")

    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"


def test_no_hsts_header_unless_it_is_switched_on(client, settings):
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

    response = client.get("/api/health/", headers={"X-Forwarded-Proto": "https"})

    assert "Strict-Transport-Security" not in response


def test_an_unlisted_host_is_refused(client, settings):
    settings.ALLOWED_HOSTS = ["api.example.test"]

    response = client.get("/api/health/", headers={"Host": "attacker.example"})

    assert response.status_code == 400
