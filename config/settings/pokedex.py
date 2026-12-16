"""Pokemon API: stateless, no database. Authenticates through the access API (ADR-0001)."""

import os

from .base import *  # noqa: F403
from .base import REST_FRAMEWORK

ROOT_URLCONF = "config.urls_pokedex"

ACCESS_API_URL = os.environ["ACCESS_API_URL"]
ACCESS_API_TIMEOUT = float(os.environ.get("ACCESS_API_TIMEOUT", "5"))

DATABASES: dict[str, dict[str, str]] = {}

REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    # No default: every pokedex view gets its authenticator injected (`AuthenticatedView`).
    "DEFAULT_AUTHENTICATION_CLASSES": [],
}
