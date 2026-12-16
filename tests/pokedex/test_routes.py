"""The pokedex API end to end: DRF authentication, services and clients, with respx for both
upstreams (the access API and PokeAPI). The rules themselves are in the service tests."""

import re
from collections.abc import Callable

import httpx
import pytest
from django.conf import LazySettings
from respx import MockRouter
from rest_framework.test import APIClient

TOKEN = "s3cr3t-token-value"
LIST_URL = "/api/pokemon/"
DETAIL_URL = "/api/pokemon/{}/"
NOT_FOUND = {"detail": "Not found."}
UNAVAILABLE = {"detail": "Service temporarily unavailable."}


@pytest.fixture(autouse=True)
def pokedex_urls(settings: LazySettings) -> None:
    settings.ROOT_URLCONF = "config.urls_pokedex"


@pytest.fixture
def api() -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {TOKEN}")
    return client


@pytest.fixture
def access_url(settings: LazySettings) -> str:
    return f"{settings.ACCESS_API_URL.rstrip('/')}/api/user/me/"


@pytest.fixture
def pokeapi_url(settings: LazySettings) -> str:
    return settings.POKEAPI_BASE_URL.rstrip("/")


@pytest.fixture
def as_user(respx_mock: MockRouter, access_url: str) -> Callable[..., None]:
    """Make the access API vouch for a user with these groups."""

    def vouch(*groups: str) -> None:
        respx_mock.get(access_url).mock(
            return_value=httpx.Response(
                200, json={"id": 1, "username": "alice", "email": "", "groups": list(groups)}
            )
        )

    return vouch


def type_payload(pokeapi_url: str, *pokemon: tuple[int, str]) -> httpx.Response:
    entries = [
        {"slot": 1, "pokemon": {"name": name, "url": f"{pokeapi_url}/pokemon/{number}/"}}
        for number, name in pokemon
    ]
    return httpx.Response(200, json={"pokemon": entries})


def pokemon_payload(number: int, name: str, *types: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": number,
            "name": name,
            "height": 17,
            "weight": 905,
            "types": [{"slot": i, "type": {"name": t}} for i, t in enumerate(types, start=1)],
        },
    )


@pytest.fixture
def pokeapi(respx_mock: MockRouter, pokeapi_url: str) -> MockRouter:
    respx_mock.get(f"{pokeapi_url}/type/fire").mock(
        return_value=type_payload(pokeapi_url, (37, "vulpix"), (4, "charmander"), (6, "charizard"))
    )
    respx_mock.get(f"{pokeapi_url}/type/flying").mock(
        return_value=type_payload(pokeapi_url, (16, "pidgey"), (6, "charizard"))
    )
    respx_mock.get(f"{pokeapi_url}/type/water").mock(
        return_value=type_payload(pokeapi_url, (7, "squirtle"))
    )
    for ident in ("charizard", "6"):
        respx_mock.get(f"{pokeapi_url}/pokemon/{ident}").mock(
            return_value=pokemon_payload(6, "charizard", "fire", "flying")
        )
    respx_mock.get(f"{pokeapi_url}/pokemon/missingno").mock(return_value=httpx.Response(404))
    return respx_mock


# ---- authentication, on both routes ----

ROUTES = [LIST_URL, DETAIL_URL.format("charizard")]


@pytest.mark.parametrize("url", ROUTES)
def test_no_token_is_a_401_that_asks_for_one(respx_mock: MockRouter, url: str) -> None:
    response = APIClient().get(url)

    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Token"


@pytest.mark.parametrize("url", ROUTES)
def test_no_token_never_reaches_the_access_api(
    respx_mock: MockRouter, access_url: str, url: str
) -> None:
    route = respx_mock.get(access_url).mock(return_value=httpx.Response(200))

    APIClient().get(url)

    assert not route.called


@pytest.mark.parametrize("url", ROUTES)
def test_a_malformed_authorization_header_is_a_401(respx_mock: MockRouter, url: str) -> None:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token two tokens")

    assert client.get(url).status_code == 401


@pytest.mark.parametrize("url", ROUTES)
def test_a_token_the_access_api_refuses_is_a_401(
    respx_mock: MockRouter, access_url: str, api: APIClient, url: str
) -> None:
    respx_mock.get(access_url).mock(return_value=httpx.Response(401))

    response = api.get(url)

    assert response.status_code == 401
    assert TOKEN not in response.content.decode()


FAILURES: dict[str, httpx.Response | Exception] = {
    "timeout": httpx.ConnectTimeout("timed out"),
    "server error": httpx.Response(500),
    "not found": httpx.Response(404),
    "not JSON": httpx.Response(200, text="<html>maintenance</html>"),
}


@pytest.mark.parametrize("url", ROUTES)
@pytest.mark.parametrize("outcome", FAILURES.values(), ids=FAILURES.keys())
def test_an_access_api_outage_is_a_generic_503_never_a_401(
    respx_mock: MockRouter,
    access_url: str,
    api: APIClient,
    url: str,
    outcome: httpx.Response | Exception,
) -> None:
    route = respx_mock.get(access_url)
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)

    response = api.get(url)

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


def test_the_callers_own_token_is_what_the_access_api_receives(
    respx_mock: MockRouter, access_url: str, api: APIClient, pokeapi: MockRouter
) -> None:
    route = respx_mock.get(access_url).mock(
        return_value=httpx.Response(
            200, json={"id": 1, "username": "alice", "email": "", "groups": []}
        )
    )

    api.get(LIST_URL)

    assert route.calls.last.request.headers["Authorization"] == f"Token {TOKEN}"


# ---- GET /api/pokemon/ ----


def test_the_list_holds_the_visible_pokemon_sorted_once_with_id_and_name_only(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user("fire", "flying")  # Charizard is in both

    response = api.get(LIST_URL)

    assert response.status_code == 200
    assert response.json() == [
        {"id": 4, "name": "charmander"},
        {"id": 6, "name": "charizard"},
        {"id": 16, "name": "pidgey"},
        {"id": 37, "name": "vulpix"},
    ]


def test_a_user_without_groups_gets_an_empty_list(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user()

    response = api.get(LIST_URL)

    assert response.status_code == 200
    assert response.json() == []


def test_a_group_pokeapi_no_longer_knows_is_skipped(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter, pokeapi_url: str
) -> None:
    pokeapi.get(f"{pokeapi_url}/type/atlantis").mock(return_value=httpx.Response(404))
    as_user("water", "atlantis")

    assert api.get(LIST_URL).json() == [{"id": 7, "name": "squirtle"}]


def test_the_list_is_a_503_when_pokeapi_is_down(
    api: APIClient, as_user: Callable[..., None], respx_mock: MockRouter, pokeapi_url: str
) -> None:
    respx_mock.get(f"{pokeapi_url}/type/fire").mock(side_effect=httpx.ConnectError("refused"))
    as_user("fire")

    response = api.get(LIST_URL)

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


# ---- GET /api/pokemon/<id or name>/ ----


def test_a_visible_pokemon_is_returned_with_its_details(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user("flying")  # one of Charizard's two types is enough

    response = api.get(DETAIL_URL.format("charizard"))

    assert response.status_code == 200
    assert response.json() == {
        "id": 6,
        "name": "charizard",
        "height": 17,
        "weight": 905,
        "types": ["fire", "flying"],
    }


def test_a_pokemon_can_be_requested_by_id(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user("fire")

    response = api.get(DETAIL_URL.format("6"))

    assert response.status_code == 200
    assert response.json()["name"] == "charizard"


def test_a_name_in_another_spelling_is_accepted(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user("fire")

    assert api.get(DETAIL_URL.format("Charizard")).status_code == 200


def test_hidden_and_missing_pokemon_get_the_identical_404(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user("water")  # Charizard exists, but this user may not see it

    hidden = api.get(DETAIL_URL.format("charizard"))
    missing = api.get(DETAIL_URL.format("missingno"))

    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json() == NOT_FOUND


def test_a_user_without_groups_sees_no_pokemon_at_all(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter
) -> None:
    as_user()

    assert api.get(DETAIL_URL.format("charizard")).json() == NOT_FOUND


def test_the_detail_is_a_503_when_pokeapi_is_down(
    api: APIClient, as_user: Callable[..., None], respx_mock: MockRouter, pokeapi_url: str
) -> None:
    respx_mock.get(f"{pokeapi_url}/pokemon/charizard").mock(return_value=httpx.Response(500))
    as_user("fire")

    response = api.get(DETAIL_URL.format("charizard"))

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


@pytest.mark.parametrize("url", ROUTES)
def test_only_get_is_allowed(
    api: APIClient, as_user: Callable[..., None], pokeapi: MockRouter, url: str
) -> None:
    as_user("fire")

    assert api.post(url).status_code == 405


# ---- what may be asked for: an id or a name as PokeAPI spells them ----

# Real Pokemon names are lowercase letters, digits and hyphens, at most 27 characters long.
MALFORMED = [
    "a" * 65,  # longer than any real name
    "char%20izard",  # a space
    "char%0Aizard",  # a newline
    "charizard;",
    "..",
    "%C3%A9",  # not ASCII
    "%3Cscript%3E",
]
WELL_FORMED = ["mr-mime", "Charizard", "6", "a" * 64]


@pytest.fixture
def pokemon_route(respx_mock: MockRouter, pokeapi_url: str):
    """Any request for a Pokemon that reaches PokeAPI. Answers 404, and records the call."""
    route = respx_mock.get(url__regex=rf"^{re.escape(pokeapi_url)}/pokemon/.*")
    route.mock(return_value=httpx.Response(404))
    return route


@pytest.mark.parametrize("identifier", MALFORMED)
def test_a_name_that_cannot_exist_is_a_plain_404_and_never_reaches_pokeapi(
    api: APIClient, as_user: Callable[..., None], pokemon_route, identifier: str
) -> None:
    as_user("fire")

    response = api.get(DETAIL_URL.format(identifier))

    assert response.status_code == 404
    assert response.json() == NOT_FOUND  # the same body as a missing or hidden Pokemon
    assert not pokemon_route.called


@pytest.mark.parametrize("identifier", WELL_FORMED)
def test_a_well_formed_name_is_looked_up(
    api: APIClient, as_user: Callable[..., None], pokemon_route, identifier: str
) -> None:
    as_user("fire")

    api.get(DETAIL_URL.format(identifier))

    assert pokemon_route.called


def test_a_malformed_name_without_a_token_is_still_a_401(
    respx_mock: MockRouter,
) -> None:
    assert APIClient().get(DETAIL_URL.format("..")).status_code == 401
