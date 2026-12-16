"""POST /api/login/ (slice 1). Contract: ADR-0003 (token, throttling) and ADR-0004 (errors)."""

from typing import Any

import pytest
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from tests.access.conftest import PASSWORD

pytestmark = pytest.mark.django_db

LOGIN_URL = "/api/login/"
LOGIN_RATE_PER_MINUTE = 10  # DEFAULT_THROTTLE_RATES["login"]


def login(username: str | None, password: str | None) -> Any:
    payload = {"username": username, "password": password}
    return APIClient().post(LOGIN_URL, {k: v for k, v in payload.items() if v}, format="json")


def test_valid_credentials_return_the_users_token(alice) -> None:
    response = login("alice", PASSWORD)

    assert response.status_code == 200
    assert response.json() == {"token": Token.objects.get(user=alice).key}


def test_logging_in_twice_returns_the_same_token(alice) -> None:
    first = login("alice", PASSWORD).json()
    second = login("alice", PASSWORD).json()

    assert first == second


def test_wrong_password_is_refused(alice) -> None:
    response = login("alice", "not-the-password")

    assert response.status_code == 400
    assert "token" not in response.json()


def test_unknown_user_gets_the_same_response_as_a_wrong_password(alice) -> None:
    wrong_password = login("alice", "not-the-password")
    unknown_user = login("nobody", "not-the-password")

    # Status and body must match exactly, or the API tells an attacker which usernames exist.
    assert unknown_user.status_code == wrong_password.status_code
    assert unknown_user.json() == wrong_password.json()


def test_inactive_user_gets_the_same_response_as_a_wrong_password(alice) -> None:
    wrong_password = login("alice", "not-the-password")
    alice.is_active = False
    alice.save()

    inactive = login("alice", PASSWORD)

    assert inactive.status_code == wrong_password.status_code
    assert inactive.json() == wrong_password.json()


@pytest.mark.parametrize(
    ("username", "password"),
    [("alice", None), (None, PASSWORD), (None, None)],
    ids=["no password", "no username", "empty body"],
)
def test_missing_field_is_a_bad_request(alice, username, password) -> None:
    assert login(username, password).status_code == 400


def test_sending_a_token_does_not_bypass_the_throttle(alice) -> None:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=alice).key}")
    wrong = {"username": "alice", "password": "not-the-password"}

    statuses = [
        client.post(LOGIN_URL, wrong, format="json").status_code
        for _ in range(LOGIN_RATE_PER_MINUTE + 1)
    ]

    assert statuses[-1] == 429


def test_an_invalid_token_header_does_not_break_login(alice) -> None:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")

    response = client.post(LOGIN_URL, {"username": "alice", "password": PASSWORD}, format="json")

    assert response.status_code == 200


def test_login_is_throttled_per_client(alice) -> None:
    for _ in range(LOGIN_RATE_PER_MINUTE):
        assert login("alice", "not-the-password").status_code == 400

    response = login("alice", PASSWORD)

    # Even correct credentials are refused past the limit; the wait time is in the header.
    assert response.status_code == 429
    assert int(response["Retry-After"]) > 0
