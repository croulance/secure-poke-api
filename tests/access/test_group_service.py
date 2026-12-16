"""GroupService.add / remove: the rules of group membership (ADR-0005), with a fake PokeAPI."""

import logging

import pytest

from access.models import TypeGroup
from access.services import GroupService, UnknownType
from clients.pokeapi import PokeApiClient, PokeApiUnavailable
from common.exceptions import UpstreamUnavailable

pytestmark = pytest.mark.django_db


class FakePokeApi(PokeApiClient):
    """Stands in for PokeApiClient: lists a few types, or is down, and counts its calls.

    It subclasses the real client so mypy checks that its methods keep the real signatures and
    return types: a change in the client breaks the fake instead of hiding until production.
    """

    def __init__(self, unavailable: bool = False) -> None:  # no HTTP, no cache: not calling super
        self.unavailable = unavailable
        self.calls = 0

    def get_types(self) -> frozenset[str]:
        self.calls += 1
        if self.unavailable:
            raise PokeApiUnavailable("down")
        return frozenset(TYPES)


TYPES = ("fire", "flying", "water", "unknown")


@pytest.fixture
def pokeapi() -> FakePokeApi:
    return FakePokeApi()


@pytest.fixture
def service(pokeapi: FakePokeApi) -> GroupService:
    return GroupService(pokeapi=pokeapi)


def names(user) -> list[str]:
    return sorted(TypeGroup.objects.filter(user=user).values_list("type_name", flat=True))


def test_add_stores_the_group_and_returns_the_groups_sorted(service, alice) -> None:
    service.add(alice, "flying")

    assert service.add(alice, "fire") == ["fire", "flying"]
    assert names(alice) == ["fire", "flying"]


@pytest.mark.parametrize("spelling", ["Fire", "FIRE", "  fire\n"])
def test_add_normalizes_the_name(service, alice, spelling: str) -> None:
    assert service.add(alice, spelling) == ["fire"]
    assert names(alice) == ["fire"]


def test_add_is_idempotent(service, alice) -> None:
    service.add(alice, "fire")

    assert service.add(alice, "Fire") == ["fire"]
    assert TypeGroup.objects.filter(user=alice).count() == 1


def test_add_accepts_whatever_pokeapi_lists(service, alice) -> None:
    # ADR-0003: `unknown` and `shadow` are types too.
    assert service.add(alice, "unknown") == ["unknown"]


def test_add_refuses_a_type_pokeapi_does_not_list(service, alice) -> None:
    with pytest.raises(UnknownType):
        service.add(alice, "banana")

    assert names(alice) == []


def test_add_when_pokeapi_is_down_stores_nothing(alice) -> None:
    service = GroupService(pokeapi=FakePokeApi(unavailable=True))

    with pytest.raises(UpstreamUnavailable):
        service.add(alice, "fire")

    assert names(alice) == []


def test_remove_deletes_the_group_and_returns_the_groups(service, alice) -> None:
    service.add(alice, "fire")
    service.add(alice, "flying")

    assert service.remove(alice, "fire") == ["flying"]
    assert names(alice) == ["flying"]


def test_remove_normalizes_the_name(service, alice) -> None:
    service.add(alice, "fire")

    assert service.remove(alice, " FIRE ") == []


def test_remove_of_a_group_the_user_does_not_have_is_not_an_error(service, alice) -> None:
    assert service.remove(alice, "fire") == []


def test_remove_does_not_need_pokeapi(pokeapi, service, alice) -> None:
    # A user must always be able to drop a group, even one PokeAPI no longer lists.
    TypeGroup.objects.create(user=alice, type_name="banana")

    assert service.remove(alice, "banana") == []
    assert pokeapi.calls == 0


def test_remove_only_touches_the_callers_groups(service, alice, django_user_model) -> None:
    bob = django_user_model.objects.create_user(username="bob", password="x")
    service.add(alice, "fire")
    service.add(bob, "fire")

    service.remove(alice, "fire")

    assert names(bob) == ["fire"]


def test_an_unavailable_pokeapi_is_logged_once_as_a_warning(alice, caplog) -> None:
    service = GroupService(pokeapi=FakePokeApi(unavailable=True))

    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamUnavailable):
        service.add(alice, "fire")

    [record] = caplog.records
    assert record.levelname == "WARNING"
    assert "upstream.unavailable" in record.getMessage()
    assert "upstream=pokeapi" in record.getMessage()


def test_nothing_is_logged_when_everything_works(service, alice, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        service.add(alice, "fire")
        service.remove(alice, "fire")
        with pytest.raises(UnknownType):
            service.add(alice, "banana")

    assert caplog.records == []


def test_available_types_are_every_type_pokeapi_lists_sorted(service) -> None:
    assert service.available_types() == ["fire", "flying", "unknown", "water"]


def test_available_types_when_pokeapi_is_down_is_an_unavailable_upstream_logged_once(
    caplog,
) -> None:
    service = GroupService(pokeapi=FakePokeApi(unavailable=True))

    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamUnavailable):
        service.available_types()

    [record] = caplog.records
    assert "upstream=pokeapi" in record.getMessage()
