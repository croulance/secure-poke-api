"""Test settings: the access API on an in-memory SQLite, so unit tests need no services.

URL-level tests of the pokedex API select its URL root with `override_settings`.
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-key")
os.environ.setdefault("POSTGRES_DB", "test")
os.environ.setdefault("POSTGRES_USER", "test")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("ACCESS_API_URL", "http://access.test")

from .access import *  # noqa: E402, F403

# What the pokedex API needs: URL-level tests select its URL root with `override_settings`.
ACCESS_API_URL = os.environ["ACCESS_API_URL"]
ACCESS_API_TIMEOUT = float(os.environ.get("ACCESS_API_TIMEOUT", "5"))

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
# WhiteNoise would warn about a missing collected-static directory; tests never serve static files.
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
ALLOWED_HOSTS = ["testserver", "localhost"]
