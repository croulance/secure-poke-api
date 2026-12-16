import pytest
from django.test import Client


@pytest.mark.parametrize("urlconf", ["config.urls_access", "config.urls_pokedex"])
def test_healthz_returns_ok(urlconf: str, settings) -> None:  # type: ignore[no-untyped-def]
    settings.ROOT_URLCONF = urlconf

    response = Client().get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
