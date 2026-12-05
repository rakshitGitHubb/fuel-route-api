"""Django settings for the fuel route API.

Everything tunable is an environment variable with a sensible default, so the
project runs with zero configuration: ``python manage.py runserver``.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes"}


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",  # route geometry compresses ~8x
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Map tile servers want to know which site is asking; Django defaults to sending nothing.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
STATIC_URL = "static/"

# Routes and geocodes are immutable enough to cache; a hit costs zero upstream calls.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# --------------------------------------------------------------------------
# Fuel-planning domain constants (from the assignment)
# --------------------------------------------------------------------------
VEHICLE_RANGE_MILES = 500.0
VEHICLE_MPG = 10.0
# The tank starts full and that first tank is not billed (override per request
# with ``start_tank_percent``). Only fuel bought at stops is charged.
DEFAULT_START_TANK_PERCENT = 100.0
# An "empty" tank still has this much reserve, enough to roll to the first pump.
EMPTY_TANK_RESERVE_MILES = 10.0

# Pulling off the route costs more than the fuel bought there: the detour
# (counted as there-and-back to the route) plus this fixed overhead for exiting,
# queueing and rejoining, priced as fuel. It only steers *which* stops the
# planner picks (so it will not hop between stations a cent apart); it is not
# added to the reported fuel cost.
STOP_OVERHEAD_MILES = 10.0

# A station counts as "on the route" when it is within this many miles of it.
# If that leaves a gap longer than the vehicle range, the planner widens the
# corridor step by step (see FUEL_CORRIDOR_STEPS_MILES) before giving up.
FUEL_CORRIDOR_STEPS_MILES = (10.0, 25.0, 50.0)

# --------------------------------------------------------------------------
# External services (both free, keyless). Swap URLs for self-hosted instances.
# --------------------------------------------------------------------------
OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
NOMINATIM_BASE_URL = os.environ.get("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")
HTTP_USER_AGENT = os.environ.get("HTTP_USER_AGENT", "fuel-route-api/1.0 (assessment project)")
HTTP_TIMEOUT_SECONDS = float(os.environ.get("HTTP_TIMEOUT_SECONDS", "20"))
ROUTE_CACHE_SECONDS = 60 * 60 * 24
