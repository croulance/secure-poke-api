"""AccessApiTokenAuthentication: the DRF authentication class of pokedex, with a fake service."""

import pytest
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from clients.access import CurrentUser
from common.exceptions import UpstreamUnavailable
from common.http import ServiceUnavailable
from pokedex.authentication import AccessApiTokenAuthentication
from pokedex.services import CurrentUserService, InvalidToken

TOKEN = "s3cr3t-token-value"
ALICE = CurrentUser(id=1, username="alice", email="", groups=("fire", "flying"))


class FakeCurrentUserService(CurrentUserService):
    """Stands in for CurrentUserService: answers with a user or raises, and records the tokens.

    It subclasses the real service so mypy checks that it keeps the real signature.
    """

    def __init__(self, outcome: CurrentUser | Exception) -> None:  # not calling super
        self.outcome = outcome
        self.tokens: list[str] = []

    def authenticate(self, token: str) -> CurrentUser:
        self.tokens.append(token)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def request_with(authorization: str | None) -> Request:
    django_request = APIRequestFactory().get("/api/pokemon/")
    if authorization is not None:
        django_request.META["HTTP_AUTHORIZATION"] = authorization
    return Request(django_request)


def backend(outcome: CurrentUser | Exception = ALICE) -> AccessApiTokenAuthentication:
    return AccessApiTokenAuthentication(service=FakeCurrentUserService(outcome))


def test_a_valid_token_authenticates_the_current_user() -> None:
    assert backend().authenticate(request_with(f"Token {TOKEN}")) == (ALICE, TOKEN)


def test_the_token_is_handed_to_the_service_unchanged() -> None:
    service = FakeCurrentUserService(ALICE)

    AccessApiTokenAuthentication(service=service).authenticate(request_with(f"Token {TOKEN}"))

    assert service.tokens == [TOKEN]


def test_no_header_leaves_the_caller_anonymous() -> None:
    service = FakeCurrentUserService(ALICE)

    assert AccessApiTokenAuthentication(service=service).authenticate(request_with(None)) is None
    assert service.tokens == []  # no pointless call to the access API


def test_another_scheme_is_left_to_other_authenticators() -> None:
    service = FakeCurrentUserService(ALICE)

    assert (
        AccessApiTokenAuthentication(service=service).authenticate(request_with("Bearer abc"))
        is None
    )
    assert service.tokens == []


@pytest.mark.parametrize("header", ["Token", "Token two tokens", "Token tokén"])
def test_a_malformed_header_is_refused_without_calling_the_access_api(header: str) -> None:
    service = FakeCurrentUserService(ALICE)

    with pytest.raises(AuthenticationFailed):
        AccessApiTokenAuthentication(service=service).authenticate(request_with(header))

    assert service.tokens == []


def test_a_refused_token_is_authentication_failed() -> None:
    with pytest.raises(AuthenticationFailed) as raised:
        backend(InvalidToken()).authenticate(request_with(f"Token {TOKEN}"))

    assert TOKEN not in str(raised.value.detail)


def test_an_unavailable_access_api_is_a_503_and_never_a_401() -> None:
    with pytest.raises(ServiceUnavailable) as raised:
        backend(UpstreamUnavailable()).authenticate(request_with(f"Token {TOKEN}"))

    assert raised.value.status_code == 503
    assert not isinstance(raised.value, AuthenticationFailed)
    assert TOKEN not in str(raised.value.detail)


def test_a_refusal_asks_for_a_token_so_it_is_a_401_not_a_403() -> None:
    assert backend().authenticate_header(request_with(None)) == "Token"
