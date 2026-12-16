"""The Django admin is how operators create users, set groups and (de)activate accounts."""

import pytest
from django.contrib import admin
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from access.models import TypeGroup

pytestmark = pytest.mark.django_db


def test_admin_login_page_is_served() -> None:
    response = Client().get("/admin/login/")

    assert response.status_code == 200


def test_the_admin_cannot_be_framed_by_another_site() -> None:
    # A page that can be framed can be dressed up to trick an operator into clicking (clickjacking).
    response = Client().get("/admin/login/")

    assert response["X-Frame-Options"] == "DENY"


@pytest.fixture
def operator(django_user_model):
    return django_user_model.objects.create_superuser(username="operator", password="x")


@pytest.fixture
def admin_client(operator) -> Client:
    client = Client()
    client.force_login(operator)
    return client


def test_a_deactivated_user_loses_api_access_with_their_token(alice) -> None:
    # Deactivating from the admin (the `is_active` checkbox) is enough: no token to revoke.
    token = Token.objects.create(user=alice)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    assert api.get("/api/user/me/").status_code == 200

    alice.is_active = False
    alice.save()

    assert api.get("/api/user/me/").status_code == 401


def test_the_user_page_edits_groups_inline(admin_client, alice) -> None:
    TypeGroup.objects.create(user=alice, type_name="fire")

    response = admin_client.get(reverse("admin:auth_user_change", args=[alice.pk]))

    assert response.status_code == 200
    assert "type_groups-0-type_name" in response.content.decode()


def test_django_groups_are_not_offered_in_the_admin() -> None:
    assert not admin.site.is_registered(Group)
