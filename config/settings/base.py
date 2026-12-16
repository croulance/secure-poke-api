"""Settings shared by both APIs. Each API extends this in its own module (ADR-0001)."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
# ADR-0004: never debug outside local experiments, so Django's HTML error page stays unreachable.
DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h]

# DRF needs the auth and contenttypes apps importable even when an API has no database.
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

WSGI_APPLICATION = "config.wsgi.application"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    # JSON only: no browsable API in responses (ADR-0004).
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_RATES": {"login": "10/min"},
}

# Logging goes to stdout. Only what matters is printed (warnings and above): Django's own
# default sends nothing anywhere when DEBUG is off, so an unexpected crash left no trace at all.
# `httpx` logs every request at INFO, which stays below this level on purpose.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}

# Per-process cache, no extra service (ADR-0003).
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# PokeAPI client (ADR-0003): timeout and cache TTL in seconds.
POKEAPI_BASE_URL = os.environ.get("POKEAPI_BASE_URL", "https://pokeapi.co/api/v2")
POKEAPI_TIMEOUT = float(os.environ.get("POKEAPI_TIMEOUT", "5"))
POKEAPI_TTL = int(os.environ.get("POKEAPI_TTL", "86400"))
