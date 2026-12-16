"""POST /api/group/<type>/add|remove/: URL-level checks. The rules are in test_group_service.py."""

import httpx
import pytest
from django.conf import settings
from respx import MockRouter
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def pokeapi(respx_mock: MockRouter):
    route = respx_mock.get(url__regex=rf"^{settings.POKEAPI_BASE_URL}/type(\?.*)?$")
    route.mock(
        return_value=httpx.Response(
            200,
            json={
                "next": None,
                "results": [
                    {"name": "fire", "url": f"{settings.POKEAPI_BASE_URL}/type/10/"},
                    {"name": "flying", "url": f"{settings.POKEAPI_BASE_URL}/type/3/"},
                ],
            },
        )
    )
    return route


@pytest.fixture
def api(alice) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=alice).key}")
    return client


@pytest.mark.parametrize("action", ["add", "remove"])
def test_a_token_is_required(action: str) -> None:
    assert APIClient().post(f"/api/group/fire/{action}/").status_code == 401


def test_add_returns_the_updated_user(api, alice, pokeapi) -> None:
    response = api.post("/api/group/Fire/add/")

    assert response.status_code == 200
    assert response.json() == {"id": alice.id, "username": "alice", "email": "", "groups": ["fire"]}
    assert api.get("/api/user/me/").json()["groups"] == ["fire"]


def test_remove_returns_the_updated_user(api, alice, pokeapi) -> None:
    api.post("/api/group/fire/add/")
    api.post("/api/group/flying/add/")

    response = api.post("/api/group/fire/remove/")

    assert response.status_code == 200
    assert response.json()["groups"] == ["flying"]


def test_an_unknown_type_is_a_plain_404(api, pokeapi) -> None:
    response = api.post("/api/group/banana/add/")

    assert response.status_code == 404
    assert list(response.json()) == ["detail"]


def test_pokeapi_down_is_a_generic_503(api, respx_mock: MockRouter) -> None:
    respx_mock.get(url__regex=rf"^{settings.POKEAPI_BASE_URL}/type").mock(
        side_effect=httpx.ConnectError("refused")
    )

    response = api.post("/api/group/fire/add/")

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable."}


@pytest.mark.parametrize("action", ["add", "remove"])
def test_only_post_is_allowed(api, action: str) -> None:
    assert api.get(f"/api/group/fire/{action}/").status_code == 405
