"""AccessClient.get_current_user: the access API's `/api/user/me/`, seen from pokedex."""

import httpx
import pytest
from respx import MockRouter

from clients.access import AccessClient, AccessInvalidToken, AccessUnavailable, CurrentUser
from tests.clients.helpers import answer_with

BASE = "https://access.test"
ME_URL = f"{BASE}/api/user/me/"
TOKEN = "s3cr3t-token-value"


@pytest.fixture
def client() -> AccessClient:
    return AccessClient(base_url=BASE, timeout=2.0)


MISSING = object()


def me_response(**changes: object) -> httpx.Response:
    """A valid `/api/user/me/` answer with `changes` applied; MISSING drops a key."""
    payload = {"id": 1, "username": "alice", "email": "", "groups": ["fire", "flying"]} | changes
    return httpx.Response(200, json={k: v for k, v in payload.items() if v is not MISSING})


def test_returns_the_current_user(respx_mock: MockRouter, client: AccessClient) -> None:
    respx_mock.get(ME_URL).mock(return_value=me_response())

    assert client.get_current_user(TOKEN) == CurrentUser(
        id=1, username="alice", email="", groups=("fire", "flying")
    )


def test_a_user_without_groups_is_valid(respx_mock: MockRouter, client: AccessClient) -> None:
    respx_mock.get(ME_URL).mock(return_value=me_response(groups=[]))

    assert client.get_current_user(TOKEN).groups == ()


def test_the_token_is_sent_as_the_callers_own(respx_mock: MockRouter, client: AccessClient) -> None:
    route = respx_mock.get(ME_URL).mock(return_value=me_response())

    client.get_current_user(TOKEN)

    assert route.calls.last.request.headers["Authorization"] == f"Token {TOKEN}"


def test_a_trailing_slash_in_the_base_url_is_fine(respx_mock: MockRouter) -> None:
    respx_mock.get(ME_URL).mock(return_value=me_response())

    assert AccessClient(base_url=f"{BASE}/", timeout=2.0).get_current_user(TOKEN).id == 1


def test_a_current_user_counts_as_authenticated() -> None:
    # DRF's IsAuthenticated reads this attribute from `request.user`.
    assert CurrentUser(id=1, username="alice", email="", groups=()).is_authenticated is True


def test_a_refused_token_is_invalid(respx_mock: MockRouter, client: AccessClient) -> None:
    respx_mock.get(ME_URL).mock(return_value=httpx.Response(401))

    with pytest.raises(AccessInvalidToken):
        client.get_current_user(TOKEN)


def test_an_invalid_token_is_not_an_outage() -> None:
    # The service answers 401 for one and 503 for the other: they must not be catchable as one.
    assert not issubclass(AccessInvalidToken, AccessUnavailable)


FAILURES: dict[str, httpx.Response | Exception] = {
    "timeout": httpx.ConnectTimeout("timed out"),
    "read timeout": httpx.ReadTimeout("timed out"),
    "connection refused": httpx.ConnectError("refused"),
    "server error": httpx.Response(500),
    "service unavailable": httpx.Response(503),
    "forbidden": httpx.Response(403),
    "not found": httpx.Response(404),
    "throttled": httpx.Response(429),
    "redirect": httpx.Response(302, headers={"Location": "https://elsewhere.test/"}),
}


@pytest.mark.parametrize("outcome", FAILURES.values(), ids=FAILURES.keys())
def test_any_other_failure_is_unavailable(
    respx_mock: MockRouter, client: AccessClient, outcome: httpx.Response | Exception
) -> None:
    answer_with(respx_mock.get(ME_URL), outcome)

    with pytest.raises(AccessUnavailable):
        client.get_current_user(TOKEN)


@pytest.mark.parametrize("outcome", FAILURES.values(), ids=FAILURES.keys())
def test_the_token_never_appears_in_an_error(
    respx_mock: MockRouter, client: AccessClient, outcome: httpx.Response | Exception
) -> None:
    answer_with(respx_mock.get(ME_URL), outcome)

    with pytest.raises(AccessUnavailable) as raised:
        client.get_current_user(TOKEN)

    assert TOKEN not in str(raised.value)
    assert TOKEN not in repr(raised.value)


UNPARSABLE = {
    "not JSON": httpx.Response(200, text="<html>maintenance</html>"),
    "not an object": httpx.Response(200, json=["alice"]),
    "no id": me_response(id=MISSING),
    "id is a string": me_response(id="1"),
    "id is a bool": me_response(id=True),
    "no username": me_response(username=MISSING),
    "username is not a string": me_response(username=7),
    "no email": me_response(email=MISSING),
    "email is not a string": me_response(email=None),
    "no groups": me_response(groups=MISSING),
    "groups is not a list": me_response(groups="fire"),
    "a group is not a string": me_response(groups=["fire", 7]),
}


@pytest.mark.parametrize("response", UNPARSABLE.values(), ids=UNPARSABLE.keys())
def test_an_unparsable_answer_is_unavailable(
    respx_mock: MockRouter, client: AccessClient, response: httpx.Response
) -> None:
    respx_mock.get(ME_URL).mock(return_value=response)

    with pytest.raises(AccessUnavailable):
        client.get_current_user(TOKEN)


def test_nothing_is_cached(respx_mock: MockRouter, client: AccessClient) -> None:
    # A deactivated user must lose access on their next request: every call asks the access API.
    route = respx_mock.get(ME_URL).mock(return_value=me_response())

    client.get_current_user(TOKEN)
    client.get_current_user(TOKEN)

    assert route.call_count == 2
