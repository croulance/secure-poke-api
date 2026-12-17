"""PokemonService: which Pokemon a user may see, from their groups, with a fake PokeAPI."""

import logging
from itertools import combinations

import pytest

from clients.access import CurrentUser
from clients.pokeapi import (
    PokeApiClient,
    PokeApiNotFound,
    PokeApiUnavailable,
    Pokemon,
    PokemonSummary,
)
from common.exceptions import UpstreamUnavailable
from pokedex.services import PokemonNotFound, PokemonService

CHARMANDER = PokemonSummary(id=4, name="charmander")
CHARIZARD = PokemonSummary(id=6, name="charizard")
SQUIRTLE = PokemonSummary(id=7, name="squirtle")
PIDGEY = PokemonSummary(id=16, name="pidgey")
VULPIX = PokemonSummary(id=37, name="vulpix")

# What the fake PokeAPI knows. Charizard is a fire AND flying Pokemon: it is listed under both.
TYPE_POKEMON = {
    "fire": (VULPIX, CHARMANDER, CHARIZARD),  # deliberately not in id order
    "flying": (PIDGEY, CHARIZARD),
    "water": (SQUIRTLE,),
}
# Every Pokemon listed under a type has its details here, with that type among its own, so the
# list and the detail can be checked against each other.
POKEMON = {
    "charmander": Pokemon(id=4, name="charmander", height=6, weight=85, type_names=("fire",)),
    "vulpix": Pokemon(id=37, name="vulpix", height=6, weight=99, type_names=("fire",)),
    "pidgey": Pokemon(id=16, name="pidgey", height=3, weight=18, type_names=("normal", "flying")),
    "charizard": Pokemon(
        id=6, name="charizard", height=17, weight=905, type_names=("fire", "flying")
    ),
    "squirtle": Pokemon(id=7, name="squirtle", height=5, weight=90, type_names=("water",)),
}


class FakePokeApi(PokeApiClient):
    """Stands in for PokeApiClient and records what it was asked.

    It subclasses the real client so mypy checks that its methods keep the real signatures and
    return types: a change in the client breaks the fake instead of hiding until production.
    """

    def __init__(self, unavailable: bool = False) -> None:  # no HTTP, no cache: not calling super
        self.unavailable = unavailable
        self.type_calls: list[str] = []
        self.pokemon_calls: list[str] = []

    def get_type_pokemon(self, type_name: str) -> tuple[PokemonSummary, ...]:
        self.type_calls.append(type_name)
        if self.unavailable:
            raise PokeApiUnavailable("down")
        if type_name not in TYPE_POKEMON:
            raise PokeApiNotFound("no such type")
        return TYPE_POKEMON[type_name]

    def get_pokemon(self, name: str) -> Pokemon:
        self.pokemon_calls.append(name)
        if self.unavailable:
            raise PokeApiUnavailable("down")
        if name not in POKEMON:
            raise PokeApiNotFound("no such Pokemon")
        return POKEMON[name]


def user_in(*groups: str) -> CurrentUser:
    return CurrentUser(id=1, username="alice", email="", groups=groups)


@pytest.fixture
def pokeapi() -> FakePokeApi:
    return FakePokeApi()


@pytest.fixture
def service(pokeapi: FakePokeApi) -> PokemonService:
    return PokemonService(pokeapi=pokeapi)


# ---- list_visible ----


def test_the_list_is_every_pokemon_of_the_users_groups_sorted_by_id(service) -> None:
    assert service.list_visible(user_in("fire", "flying")) == [
        CHARMANDER,
        CHARIZARD,
        PIDGEY,
        VULPIX,
    ]


def test_a_pokemon_with_several_types_is_listed_once(service) -> None:
    visible = service.list_visible(user_in("fire", "flying"))  # Charizard is in both groups

    assert visible.count(CHARIZARD) == 1


def test_the_order_of_the_groups_does_not_change_the_list(service) -> None:
    assert service.list_visible(user_in("flying", "fire")) == service.list_visible(
        user_in("fire", "flying")
    )


def test_one_group_lists_only_its_pokemon(service) -> None:
    assert service.list_visible(user_in("water")) == [SQUIRTLE]


def test_a_user_without_groups_sees_nothing_and_triggers_no_call(service, pokeapi) -> None:
    assert service.list_visible(user_in()) == []
    assert pokeapi.type_calls == []


def test_only_the_users_own_groups_are_looked_up(service, pokeapi) -> None:
    service.list_visible(user_in("fire"))

    assert pokeapi.type_calls == ["fire"]


def test_a_group_pokeapi_no_longer_knows_is_skipped(service) -> None:
    assert service.list_visible(user_in("fire", "atlantis")) == [CHARMANDER, CHARIZARD, VULPIX]


def test_a_user_whose_only_group_is_unknown_sees_nothing(service) -> None:
    assert service.list_visible(user_in("atlantis")) == []


def test_an_unavailable_pokeapi_is_an_unavailable_upstream_never_a_partial_list() -> None:
    service = PokemonService(pokeapi=FakePokeApi(unavailable=True))

    with pytest.raises(UpstreamUnavailable):
        service.list_visible(user_in("fire", "water"))


# ---- get_visible ----


def test_a_pokemon_of_one_of_the_users_groups_is_visible(service) -> None:
    assert service.get_visible(user_in("water"), "squirtle") == POKEMON["squirtle"]


def test_one_matching_type_is_enough_for_a_pokemon_with_several(service) -> None:
    charizard = POKEMON["charizard"]  # fire and flying

    assert service.get_visible(user_in("fire"), "charizard") == charizard
    assert service.get_visible(user_in("flying"), "charizard") == charizard
    assert service.get_visible(user_in("water", "flying"), "charizard") == charizard


def test_a_pokemon_of_none_of_the_users_groups_is_hidden(service) -> None:
    with pytest.raises(PokemonNotFound):
        service.get_visible(user_in("water"), "charizard")


def test_a_user_without_groups_sees_no_pokemon_at_all(service) -> None:
    with pytest.raises(PokemonNotFound):
        service.get_visible(user_in(), "charizard")


def test_a_missing_pokemon_is_not_found(service) -> None:
    with pytest.raises(PokemonNotFound):
        service.get_visible(user_in("fire"), "missingno")


def test_hidden_and_missing_are_indistinguishable(service) -> None:
    with pytest.raises(PokemonNotFound) as hidden:
        service.get_visible(user_in("water"), "charizard")
    with pytest.raises(PokemonNotFound) as missing:
        service.get_visible(user_in("water"), "missingno")

    assert type(hidden.value) is type(missing.value)
    assert hidden.value.args == missing.value.args == ()


def test_the_list_and_the_detail_agree_on_what_a_user_may_see(service) -> None:
    listed_somewhere = {p.name for pokemon in TYPE_POKEMON.values() for p in pokemon}
    assert listed_somewhere <= set(POKEMON), "the fake lists a Pokemon it has no details for"

    types = list(TYPE_POKEMON)
    every_group_set = [c for n in range(len(types) + 1) for c in combinations(types, n)]
    for groups in every_group_set:
        user = user_in(*groups)
        in_list = {p.id for p in service.list_visible(user)}
        for name, pokemon in POKEMON.items():
            try:
                service.get_visible(user, name)
                openable = True
            except PokemonNotFound:
                openable = False
            assert openable == (pokemon.id in in_list), f"{name} for groups {groups}"


def test_an_unavailable_pokeapi_is_an_unavailable_upstream() -> None:
    service = PokemonService(pokeapi=FakePokeApi(unavailable=True))

    with pytest.raises(UpstreamUnavailable):
        service.get_visible(user_in("fire"), "charizard")


def test_the_name_reaches_the_client_as_it_came(service, pokeapi) -> None:
    # Normalizing is the client's job, so a spelling the client accepts must not be altered here.
    with pytest.raises(PokemonNotFound):
        service.get_visible(user_in("fire"), "Charizard")

    assert pokeapi.pokemon_calls == ["Charizard"]


def test_an_unavailable_pokeapi_is_logged_once_per_failed_request(caplog) -> None:
    service = PokemonService(pokeapi=FakePokeApi(unavailable=True))

    with caplog.at_level(logging.WARNING):
        with pytest.raises(UpstreamUnavailable):
            service.list_visible(user_in("fire", "water"))  # two groups, but it stops at the first
        with pytest.raises(UpstreamUnavailable):
            service.get_visible(user_in("fire"), "charizard")

    assert [record.levelname for record in caplog.records] == ["WARNING", "WARNING"]
    assert all("upstream=pokeapi" in record.getMessage() for record in caplog.records)
    assert all("upstream.unavailable" in record.getMessage() for record in caplog.records)


def test_a_hidden_pokemon_and_a_dead_group_are_not_logged(service, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        service.list_visible(user_in("fire", "atlantis"))  # PokeAPI no longer knows `atlantis`
        with pytest.raises(PokemonNotFound):
            service.get_visible(user_in("water"), "charizard")  # hidden
        with pytest.raises(PokemonNotFound):
            service.get_visible(user_in("fire"), "missingno")  # missing

    assert caplog.records == []
