"""CurrentUserService.authenticate: who is calling, according to a fake access API."""

import logging

import pytest

from clients.access import AccessClient, AccessInvalidToken, AccessUnavailable, CurrentUser
from common.exceptions import UpstreamUnavailable
from pokedex.services import CurrentUserService, InvalidToken

TOKEN = "s3cr3t-token-value"
ALICE = CurrentUser(id=1, username="alice", email="", groups=("fire", "flying"))


class FakeAccessClient(AccessClient):
    """Stands in for AccessClient: answers with a user or raises, and records the tokens it got.

    It subclasses the real client so mypy checks that its method keeps the real signature and
    return type: a change in the client breaks the fake instead of hiding until production.
    """

    def __init__(self, outcome: CurrentUser | Exception) -> None:  # no HTTP: not calling super
        self.outcome = outcome
        self.tokens: list[str] = []

    def get_current_user(self, token: str) -> CurrentUser:
        self.tokens.append(token)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def test_returns_the_user_the_access_api_names() -> None:
    service = CurrentUserService(access=FakeAccessClient(ALICE))

    assert service.authenticate(TOKEN) == ALICE


def test_the_token_is_passed_through_unchanged() -> None:
    access = FakeAccessClient(ALICE)

    CurrentUserService(access=access).authenticate(TOKEN)

    assert access.tokens == [TOKEN]


def test_a_refused_token_is_an_invalid_token() -> None:
    service = CurrentUserService(access=FakeAccessClient(AccessInvalidToken("refused")))

    with pytest.raises(InvalidToken):
        service.authenticate(TOKEN)


def test_an_unavailable_access_api_is_an_unavailable_upstream() -> None:
    service = CurrentUserService(access=FakeAccessClient(AccessUnavailable("down")))

    with pytest.raises(UpstreamUnavailable):
        service.authenticate(TOKEN)


def test_an_invalid_token_is_not_an_outage() -> None:
    # The view answers 401 for one and 503 for the other: they must not be catchable as one.
    assert not issubclass(InvalidToken, UpstreamUnavailable)


@pytest.mark.parametrize(
    "failure",
    [AccessInvalidToken("refused"), AccessUnavailable("down")],
    ids=["invalid token", "unavailable"],
)
def test_the_token_never_appears_in_an_error(failure: Exception) -> None:
    service = CurrentUserService(access=FakeAccessClient(failure))

    with pytest.raises((InvalidToken, UpstreamUnavailable)) as raised:
        service.authenticate(TOKEN)

    assert TOKEN not in str(raised.value)
    assert TOKEN not in repr(raised.value)


def test_nothing_is_cached() -> None:
    # A deactivated user must lose access on their next request: every call asks the access API.
    access = FakeAccessClient(ALICE)
    service = CurrentUserService(access=access)

    service.authenticate(TOKEN)
    service.authenticate(TOKEN)

    assert access.tokens == [TOKEN, TOKEN]


def test_an_unavailable_access_api_is_logged_as_an_error_without_the_token(caplog) -> None:
    service = CurrentUserService(
        access=FakeAccessClient(AccessUnavailable("unexpected status 500"))
    )

    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamUnavailable):
        service.authenticate(TOKEN)

    [record] = caplog.records
    assert record.levelname == "ERROR"  # every pokedex request fails while this lasts
    assert "upstream.unavailable" in record.getMessage()
    assert "upstream=access" in record.getMessage()
    assert "unexpected status 500" in record.getMessage()
    assert TOKEN not in caplog.text


def test_nothing_is_logged_for_a_good_or_a_refused_token(caplog) -> None:
    with caplog.at_level(logging.WARNING):
        CurrentUserService(access=FakeAccessClient(ALICE)).authenticate(TOKEN)
        with pytest.raises(InvalidToken):
            CurrentUserService(access=FakeAccessClient(AccessInvalidToken())).authenticate(TOKEN)

    assert caplog.records == []
