"""Django settings for the Weather-Aware Truck Routing API.

Every environment-specific value comes from an environment variable. For local
development those variables are read from ``backend/.env`` (see ``.env.example``).
Real environment variables always take precedence over the ``.env`` file.
"""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from config import env

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")  # does not override variables already set in the environment

# --- Core -------------------------------------------------------------------

DEBUG = env.get_bool("DJANGO_DEBUG", default=False)
SECRET_KEY = env.require_str("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env.get_list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
# Render sets this to the service's public host name, so the service answers on its own address without
# having to list it by hand. A custom domain still goes in DJANGO_ALLOWED_HOSTS.
_render_host = env.get_str("RENDER_EXTERNAL_HOSTNAME")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# --- Applications -----------------------------------------------------------
# Only what the API actually needs. Auth, sessions, admin and the ORM are left out on
# purpose: the service is a stateless proxy/analysis layer with no users and no stored data.

INSTALLED_APPS = [
    "corsheaders",
    "rest_framework",
    "apps.core",
    "apps.routing",
    "apps.weather",
    "apps.risk",
    "apps.recommendations",
]

MIDDLEWARE = [
    # First, so it compresses the finished response. The forecast timeline is several MB of repetitive JSON
    # (about 20x smaller compressed). Nothing in any response is a secret, so compression leaks nothing.
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",  # must come before any middleware that can emit a response
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    # Adds "X-Frame-Options: DENY". The API serves JSON only, so nothing should ever be shown in a frame.
    # (No CSRF middleware on purpose: there are no sessions, cookies or logins to forge a request against.)
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# --- Transport security (production) ----------------------------------------
# All off by default so local development over plain http keeps working. Turn them on where the service
# is reached over https (see docs/DEPLOYMENT.md).
#
# Render, like most hosts, ends TLS at its own proxy and forwards plain http with "X-Forwarded-Proto".
# Only trust that header when such a proxy really sits in front, because a client could otherwise set
# it themselves.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env.get_bool("DJANGO_TRUST_PROXY_SSL_HEADER") else None
SECURE_SSL_REDIRECT = env.get_bool("DJANGO_SSL_REDIRECT")
if SECURE_SSL_REDIRECT and SECURE_PROXY_SSL_HEADER is None:
    raise ImproperlyConfigured(
        "DJANGO_SSL_REDIRECT=true needs DJANGO_TRUST_PROXY_SSL_HEADER=true behind a TLS-terminating proxy; "
        "otherwise every request, including those already on https, would be redirected forever."
    )
# The platform's health probe may call over plain http, so it is never redirected.
SECURE_REDIRECT_EXEMPT = [r"^api/health/$"]
# Strict-Transport-Security max-age in seconds. 0 (off) until https is confirmed working, then raise it
# gradually: browsers remember this and refuse plain http for that long.
SECURE_HSTS_SECONDS = env.get_non_negative_int("DJANGO_HSTS_SECONDS", default=0)

# No database: an empty dict makes Django use its dummy backend, so any accidental ORM
# use fails loudly instead of silently creating a SQLite file.
DATABASES: dict[str, dict[str, object]] = {}

# --- Internationalisation ---------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

# --- Django REST Framework --------------------------------------------------

REST_FRAMEWORK = {
    # JSON only: no browsable API, so no templates or static files are needed.
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    # Public, unauthenticated API (no users exist). Stated explicitly rather than inherited.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

# --- CORS -------------------------------------------------------------------
# Defaults match the Vite dev server. Override with a comma-separated list per environment.

CORS_ALLOWED_ORIGINS = env.get_list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173", "http://127.0.0.1:5173"],
)
CORS_URLS_REGEX = r"^/api/.*$"  # only the API surface is cross-origin accessible
CORS_ALLOW_METHODS = ["GET", "POST", "OPTIONS"]
CORS_ALLOW_HEADERS = ["accept", "content-type"]  # no auth/CSRF headers: the API has neither

# --- Logging ----------------------------------------------------------------

# A blank value (easy to leave in a hosting dashboard) means "use the default"; anything that is not a log
# level stops startup with a clear message instead of an obscure logging error.
LOG_LEVEL = env.get_choice("LOG_LEVEL", ("debug", "info", "warning", "error", "critical"), default="info").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s [%(name)s] %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        # httpx logs every request URL at INFO. The Geocoding API takes its key as a URL query
        # parameter, so these must never log below WARNING (and warnings carry no URLs).
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}

# --- External services ------------------------------------------------------
# Server-side only. These keys must never be sent to the browser or logged.
# Open-Meteo needs no key for its free, non-commercial tier.

GOOGLE_ROUTES_API_KEY = env.get_str("GOOGLE_ROUTES_API_KEY")
# One server key with both the Routes and Geocoding APIs enabled is enough; set
# GOOGLE_GEOCODING_API_KEY only if you want a separate key for geocoding.
GOOGLE_GEOCODING_API_KEY = env.get_str("GOOGLE_GEOCODING_API_KEY") or GOOGLE_ROUTES_API_KEY

# Which provider plans routes and geocodes addresses. Google is the default. OpenRouteService is an
# optional free-tier alternative for trying the app without a Google key (no traffic; alternative
# routes only on trips under about 100 km). The map in the browser still needs a Google key.
ROUTING_PROVIDERS = ("google", "openrouteservice")
ROUTING_PROVIDER = env.get_choice("ROUTING_PROVIDER", ROUTING_PROVIDERS, default="google")
OPENROUTESERVICE_API_KEY = env.get_str("OPENROUTESERVICE_API_KEY")

# Per-request timeout (seconds) for every outbound call to a third-party API.
UPSTREAM_TIMEOUT_SECONDS = env.get_positive_float("UPSTREAM_TIMEOUT_SECONDS", default=10.0)

# --- Caching ----------------------------------------------------------------
# In-process memory cache: enough for one server process. Point this at Redis (or similar) to
# share cached forecasts across several workers.

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "spotter-default",
    }
}

# How long a cached hourly forecast is reused. Open-Meteo refreshes its models about hourly.
WEATHER_CACHE_TTL_SECONDS = env.get_positive_float("WEATHER_CACHE_TTL_SECONDS", default=1800.0)
