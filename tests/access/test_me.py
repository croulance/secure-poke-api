"""GET /api/user/me/: the contract `pokedex` relies on to know the caller and their groups."""

import pytest
from django.contrib.auth.models import Group
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from access.models import TypeGroup

pytestmark = pytest.mark.django_db

ME_URL = "/api/user/me/"


def client_for(user) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=user).key}")
    return client


def test_no_token_is_unauthorized() -> None:
    assert APIClient().get(ME_URL).status_code == 401


def test_an_invalid_token_is_unauthorized() -> None:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")

    assert client.get(ME_URL).status_code == 401


def test_returns_the_user_and_their_groups_sorted(alice) -> None:
    TypeGroup.objects.create(user=alice, type_name="flying")
    TypeGroup.objects.create(user=alice, type_name="fire")

    response = client_for(alice).get(ME_URL)

    assert response.status_code == 200
    assert response.json() == {
        "id": alice.id,
        "username": "alice",
        "email": "",
        "groups": ["fire", "flying"],
    }


def test_a_user_without_groups_gets_an_empty_list(alice) -> None:
    assert client_for(alice).get(ME_URL).json()["groups"] == []


def test_only_the_callers_groups_are_returned(alice, django_user_model) -> None:
    bob = django_user_model.objects.create_user(username="bob", password="x")
    TypeGroup.objects.create(user=bob, type_name="water")

    assert client_for(alice).get(ME_URL).json()["groups"] == []


def test_django_groups_are_not_type_groups(alice) -> None:
    alice.groups.add(Group.objects.create(name="staff"))

    assert client_for(alice).get(ME_URL).json()["groups"] == []
