"""PokeApiClient: typed results, pagination, upstream failures, not found, cache."""

import re
from collections.abc import Callable
from uuid import uuid4

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache
from respx import MockRouter

from clients.pokeapi import (
    PokeApiClient,
    PokeApiNotFound,
    PokeApiUnavailable,
    Pokemon,
    PokemonSummary,
)
from tests.clients.helpers import answer_with

BASE = "https://pokeapi.test/api/v2"
TYPES_URL = re.compile(rf"^{re.escape(BASE)}/type(\?.*)?$")


def type_url(position: int) -> str:
    return f"{BASE}/type/{position}/"


def serve_types(names: list[str]) -> Callable[[httpx.Request], httpx.Response]:
    """A fake `GET /type` that pages like the real one: 20 results unless `limit` says otherwise."""

    def handler(request: httpx.Request) -> httpx.Response:
        limit = int(request.url.params.get("limit", 20))
        offset = int(request.url.params.get("offset", 0))
        has_more = offset + limit < len(names)
        return httpx.Response(
            200,
            json={
                "count": len(names),
                "next": f"{BASE}/type?offset={offset + limit}&limit={limit}" if has_more else None,
                "previous": None,
                "results": [
                    {"name": name, "url": type_url(offset + position)}
                    for position, name in enumerate(names[offset : offset + limit], start=1)
                ],
            },
        )

    return handler


@pytest.fixture
def client() -> PokeApiClient:
    # A cache of its own per test: LocMemCache instances with one name share their storage.
    cache = LocMemCache(f"pokeapi-test-{uuid4()}", {})
    return PokeApiClient(base_url=BASE, timeout=2.0, ttl=60, cache=cache)


def test_get_types_returns_the_type_names(respx_mock: MockRouter, client: PokeApiClient) -> None:
    respx_mock.get(url__regex=TYPES_URL).mock(side_effect=serve_types(["fire", "water"]))

    assert client.get_types() == frozenset({"fire", "water"})


def test_get_types_returns_every_page(respx_mock: MockRouter, client: PokeApiClient) -> None:
    # The real API holds 21 types and answers 20 by default: the last one must not be lost.
    names = [f"type-{number}" for number in range(21)]
    respx_mock.get(url__regex=TYPES_URL).mock(side_effect=serve_types(names))

    result = client.get_types()

    assert result == frozenset(names)


FAILURES: dict[str, httpx.Response | Exception] = {
    "timeout": httpx.ConnectTimeout("timed out"),
    "connection refused": httpx.ConnectError("refused"),
    "server error": httpx.Response(500),
    "service unavailable": httpx.Response(503),
    "unexpected 404": httpx.Response(404),
}


@pytest.mark.parametrize("outcome", FAILURES.values(), ids=FAILURES.keys())
def test_upstream_failure_is_unavailable(
    respx_mock: MockRouter, client: PokeApiClient, outcome: httpx.Response | Exception
) -> None:
    answer_with(respx_mock.get(url__regex=TYPES_URL), outcome)

    with pytest.raises(PokeApiUnavailable):
        client.get_types()


UNPARSABLE = {
    "not JSON": httpx.Response(200, text="<html>maintenance</html>"),
    "not an object": httpx.Response(200, json=["fire", "water"]),
    "no results": httpx.Response(200, json={"unexpected": []}),
    "results is not a list": httpx.Response(200, json={"results": "nope"}),
    "entry without a name": httpx.Response(200, json={"results": [{"url": "x"}]}),
}


@pytest.mark.parametrize("response", UNPARSABLE.values(), ids=UNPARSABLE.keys())
def test_unparsable_payload_is_unavailable(
    respx_mock: MockRouter, client: PokeApiClient, response: httpx.Response
) -> None:
    respx_mock.get(url__regex=TYPES_URL).mock(return_value=response)

    with pytest.raises(PokeApiUnavailable):
        client.get_types()


def test_second_call_is_served_from_the_cache(
    respx_mock: MockRouter, client: PokeApiClient
) -> None:
    route = respx_mock.get(url__regex=TYPES_URL).mock(side_effect=serve_types(["fire"]))
    first = client.get_types()
    calls_after_first = route.call_count

    second = client.get_types()

    assert second == first
    assert route.call_count == calls_after_first


def test_a_failure_is_not_cached(respx_mock: MockRouter, client: PokeApiClient) -> None:
    route = respx_mock.get(url__regex=TYPES_URL)
    route.mock(side_effect=httpx.ConnectTimeout("timed out"))
    with pytest.raises(PokeApiUnavailable):
        client.get_types()

    route.mock(side_effect=serve_types(["fire"]))

    assert client.get_types() == frozenset({"fire"})


POKEMON_URL = re.compile(rf"^{re.escape(BASE)}/pokemon/[^/]+$")


def charizard_payload() -> dict[str, object]:
    """The parts of PokeAPI's `GET /pokemon/charizard` that we read."""
    return {
        "id": 6,
        "name": "charizard",
        "height": 17,
        "weight": 905,
        "types": [
            {"slot": 1, "type": {"name": "fire", "url": type_url(10)}},
            {"slot": 2, "type": {"name": "flying", "url": type_url(3)}},
        ],
    }


def test_get_pokemon_returns_typed_entity(respx_mock: MockRouter, client: PokeApiClient) -> None:
    respx_mock.get(f"{BASE}/pokemon/charizard").mock(
        return_value=httpx.Response(200, json=charizard_payload())
    )

    assert client.get_pokemon("charizard") == Pokemon(
        id=6, name="charizard", height=17, weight=905, type_names=("fire", "flying")
    )


def test_missing_pokemon_is_not_found(respx_mock: MockRouter, client: PokeApiClient) -> None:
    respx_mock.get(f"{BASE}/pokemon/not-a-pokemon").mock(return_value=httpx.Response(404))

    with pytest.raises(PokeApiNotFound):
        client.get_pokemon("not-a-pokemon")


def test_not_found_is_not_an_outage() -> None:
    # The service answers 404 for one and 503 for the other: they must not be catchable as one.
    assert not issubclass(PokeApiNotFound, PokeApiUnavailable)


POKEMON_FAILURES = {key: value for key, value in FAILURES.items() if key != "unexpected 404"}


@pytest.mark.parametrize("outcome", POKEMON_FAILURES.values(), ids=POKEMON_FAILURES.keys())
def test_pokemon_upstream_failure_is_unavailable(
    respx_mock: MockRouter, client: PokeApiClient, outcome: httpx.Response | Exception
) -> None:
    answer_with(respx_mock.get(url__regex=POKEMON_URL), outcome)

    with pytest.raises(PokeApiUnavailable):
        client.get_pokemon("charizard")


MISSING = object()


def pokemon_response(**changes: object) -> httpx.Response:
    """A valid `GET /pokemon/charizard` answer with `changes` applied; MISSING drops a key."""
    payload = charizard_payload() | changes
    return httpx.Response(200, json={k: v for k, v in payload.items() if v is not MISSING})


UNPARSABLE_POKEMON = {
    "not JSON": httpx.Response(200, text="<html>maintenance</html>"),
    "not an object": httpx.Response(200, json=["charizard"]),
    "no id": pokemon_response(id=MISSING),
    "id is not an int": pokemon_response(id="6"),
    "id is a bool": pokemon_response(id=True),
    "no name": pokemon_response(name=MISSING),
    "no height": pokemon_response(height=MISSING),
    "height is not an int": pokemon_response(height="17"),
    "no weight": pokemon_response(weight=MISSING),
    "weight is a bool": pokemon_response(weight=True),
    "no types": pokemon_response(types=MISSING),
    "types is not a list": pokemon_response(types="fire"),
    "type without a name": pokemon_response(types=[{"slot": 1, "type": {}}]),
}


@pytest.mark.parametrize("response", UNPARSABLE_POKEMON.values(), ids=UNPARSABLE_POKEMON.keys())
def test_unparsable_pokemon_is_unavailable(
    respx_mock: MockRouter, client: PokeApiClient, response: httpx.Response
) -> None:
    respx_mock.get(url__regex=POKEMON_URL).mock(return_value=response)

    with pytest.raises(PokeApiUnavailable):
        client.get_pokemon("charizard")


def test_second_pokemon_call_is_served_from_the_cache(
    respx_mock: MockRouter, client: PokeApiClient
) -> None:
    route = respx_mock.get(f"{BASE}/pokemon/charizard").mock(
        return_value=httpx.Response(200, json=charizard_payload())
    )
    first = client.get_pokemon("charizard")

    second = client.get_pokemon("charizard")

    assert second == first
    assert route.call_count == 1


def test_pokemon_are_cached_per_name(respx_mock: MockRouter, client: PokeApiClient) -> None:
    payload = charizard_payload() | {"id": 7, "name": "squirtle"}
    respx_mock.get(f"{BASE}/pokemon/charizard").mock(
        return_value=httpx.Response(200, json=charizard_payload())
    )
    respx_mock.get(f"{BASE}/pokemon/squirtle").mock(return_value=httpx.Response(200, json=payload))

    assert client.get_pokemon("charizard").name == "charizard"
    assert client.get_pokemon("squirtle").name == "squirtle"


def test_a_pokemon_failure_is_not_cached(respx_mock: MockRouter, client: PokeApiClient) -> None:
    route = respx_mock.get(f"{BASE}/pokemon/charizard")
    route.mock(return_value=httpx.Response(500))
    with pytest.raises(PokeApiUnavailable):
        client.get_pokemon("charizard")

    route.mock(return_value=httpx.Response(200, json=charizard_payload()))

    assert client.get_pokemon("charizard").name == "charizard"


def test_a_missing_pokemon_is_not_cached(respx_mock: MockRouter, client: PokeApiClient) -> None:
    route = respx_mock.get(f"{BASE}/pokemon/charizard")
    route.mock(return_value=httpx.Response(404))
    with pytest.raises(PokeApiNotFound):
        client.get_pokemon("charizard")

    route.mock(return_value=httpx.Response(200, json=charizard_payload()))

    assert client.get_pokemon("charizard").name == "charizard"


def test_a_name_cannot_change_the_endpoint(respx_mock: MockRouter, client: PokeApiClient) -> None:
    # Names come from clients: a slash must stay inside the one path segment after /pokemon/.
    pokemon = respx_mock.get(url__regex=POKEMON_URL).mock(return_value=httpx.Response(404))
    types = respx_mock.get(url__regex=TYPES_URL).mock(return_value=httpx.Response(200, json={}))

    with pytest.raises(PokeApiNotFound):
        client.get_pokemon("../type/1")

    assert pokemon.call_count == 1
    assert not types.called


@pytest.mark.parametrize("spelling", ["Charizard", "  charizard\n", "CHARIZARD"])
def test_a_pokemon_is_looked_up_by_its_normalized_name(
    respx_mock: MockRouter, client: PokeApiClient, spelling: str
) -> None:
    route = respx_mock.get(f"{BASE}/pokemon/charizard").mock(
        return_value=httpx.Response(200, json=charizard_payload())
    )

    assert client.get_pokemon(spelling).name == "charizard"
    assert route.called


def test_every_spelling_shares_one_cache_entry(
    respx_mock: MockRouter, client: PokeApiClient
) -> None:
    route = respx_mock.get(f"{BASE}/pokemon/charizard").mock(
        return_value=httpx.Response(200, json=charizard_payload())
    )

    client.get_pokemon("Charizard")
    client.get_pokemon("charizard")
    client.get_pokemon(" CHARIZARD ")

    assert route.call_count == 1


TYPE_URL = re.compile(rf"^{re.escape(BASE)}/type/[^/]+$")


def pokemon_url(pokemon_id: int) -> str:
    return f"{BASE}/pokemon/{pokemon_id}/"


def fire_payload() -> dict[str, object]:
    """The parts of PokeAPI's `GET /type/fire` that we read."""
    return {
        "id": 10,
        "name": "fire",
        "pokemon": [
            {"slot": 1, "pokemon": {"name": "charmander", "url": pokemon_url(4)}},
            {"slot": 1, "pokemon": {"name": "charizard", "url": pokemon_url(6)}},
            {"slot": 2, "pokemon": {"name": "vulpix", "url": pokemon_url(37)}},
        ],
    }


def test_get_type_pokemon_returns_typed_entities(
    respx_mock: MockRouter, client: PokeApiClient
) -> None:
    respx_mock.get(f"{BASE}/type/fire").mock(return_value=httpx.Response(200, json=fire_payload()))

    assert client.get_type_pokemon("fire") == (
        PokemonSummary(id=4, name="charmander"),
        PokemonSummary(id=6, name="charizard"),
        PokemonSummary(id=37, name="vulpix"),
    )


def test_a_type_without_pokemon_is_valid(respx_mock: MockRouter, client: PokeApiClient) -> None:
    respx_mock.get(f"{BASE}/type/stellar").mock(
        return_value=httpx.Response(200, json={"id": 19, "name": "stellar", "pokemon": []})
    )

    assert client.get_type_pokemon("stellar") == ()


def test_a_missing_type_is_not_found(respx_mock: MockRouter, client: PokeApiClient) -> None:
    respx_mock.get(f"{BASE}/type/nope").mock(return_value=httpx.Response(404))

    with pytest.raises(PokeApiNotFound):
        client.get_type_pokemon("nope")


@pytest.mark.parametrize("outcome", POKEMON_FAILURES.values(), ids=POKEMON_FAILURES.keys())
def test_type_pokemon_upstream_failure_is_unavailable(
    respx_mock: MockRouter, client: PokeApiClient, outcome: httpx.Response | Exception
) -> None:
    answer_with(respx_mock.get(url__regex=TYPE_URL), outcome)

    with pytest.raises(PokeApiUnavailable):
        client.get_type_pokemon("fire")


def type_payload(*entries: object) -> httpx.Response:
    return httpx.Response(200, json={"id": 10, "name": "fire", "pokemon": list(entries)})


UNPARSABLE_TYPE_POKEMON = {
    "not JSON": httpx.Response(200, text="<html>maintenance</html>"),
    "not an object": httpx.Response(200, json=["charizard"]),
    "no pokemon list": httpx.Response(200, json={"id": 10, "name": "fire"}),
    "pokemon is not a list": httpx.Response(200, json={"pokemon": "charizard"}),
    "entry is not an object": type_payload("charizard"),
    "entry without a pokemon": type_payload({"slot": 1}),
    "pokemon without a name": type_payload({"pokemon": {"url": pokemon_url(6)}}),
    "pokemon without a url": type_payload({"pokemon": {"name": "charizard"}}),
    "url is not a string": type_payload({"pokemon": {"name": "charizard", "url": 6}}),
    "url without an id": type_payload(
        {"pokemon": {"name": "charizard", "url": f"{BASE}/pokemon/charizard/"}}
    ),
    "url is not a pokemon url": type_payload(
        {"pokemon": {"name": "charizard", "url": f"{BASE}/type/6/"}}
    ),
}


@pytest.mark.parametrize(
    "response", UNPARSABLE_TYPE_POKEMON.values(), ids=UNPARSABLE_TYPE_POKEMON.keys()
)
def test_unparsable_type_pokemon_is_unavailable(
    respx_mock: MockRouter, client: PokeApiClient, response: httpx.Response
) -> None:
    respx_mock.get(url__regex=TYPE_URL).mock(return_value=response)

    with pytest.raises(PokeApiUnavailable):
        client.get_type_pokemon("fire")


def test_the_pokemon_id_is_read_with_or_without_a_trailing_slash(
    respx_mock: MockRouter, client: PokeApiClient
) -> None:
    respx_mock.get(f"{BASE}/type/fire").mock(
        return_value=type_payload({"pokemon": {"name": "charizard", "url": f"{BASE}/pokemon/6"}})
    )

    assert client.get_type_pokemon("fire") == (PokemonSummary(id=6, name="charizard"),)


def test_second_type_pokemon_call_is_served_from_the_cache(
    respx_mock: MockRouter, client: PokeApiClient
) -> None:
    route = respx_mock.get(f"{BASE}/type/fire").mock(
        return_value=httpx.Response(200, json=fire_payload())
    )

    first = client.get_type_pokemon("fire")
    second = client.get_type_pokemon("Fire")

    assert second == first
    assert route.call_count == 1


def test_type_pokemon_are_cached_per_type(respx_mock: MockRouter, client: PokeApiClient) -> None:
    respx_mock.get(f"{BASE}/type/fire").mock(return_value=httpx.Response(200, json=fire_payload()))
    respx_mock.get(f"{BASE}/type/water").mock(
        return_value=type_payload({"pokemon": {"name": "squirtle", "url": pokemon_url(7)}})
    )

    assert len(client.get_type_pokemon("fire")) == 3
    assert len(client.get_type_pokemon("water")) == 1


@pytest.mark.parametrize("failure", [httpx.Response(500), httpx.Response(404)], ids=["500", "404"])
def test_a_type_pokemon_failure_is_not_cached(
    respx_mock: MockRouter, client: PokeApiClient, failure: httpx.Response
) -> None:
    route = respx_mock.get(f"{BASE}/type/fire")
    route.mock(return_value=failure)
    with pytest.raises((PokeApiUnavailable, PokeApiNotFound)):
        client.get_type_pokemon("fire")

    route.mock(return_value=httpx.Response(200, json=fire_payload()))

    assert len(client.get_type_pokemon("fire")) == 3
