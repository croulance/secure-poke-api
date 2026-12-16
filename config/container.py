"""Builders that assemble a service and its client from settings (ADR-0002, ADR-0003).

The two deployables share this module, but each one's settings install only its own app. So the
`access` services, which own Django models, are imported inside their builder and not at the
top: importing them in the pokedex process would fail on `access.models`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.conf import settings
from django.core.cache import caches

from clients.access import AccessClient
from clients.pokeapi import PokeApiClient
from pokedex.services import CurrentUserService, PokemonService

if TYPE_CHECKING:
    from access.services import GroupService


def _build_pokeapi_client() -> PokeApiClient:
    return PokeApiClient(
        base_url=settings.POKEAPI_BASE_URL,
        timeout=settings.POKEAPI_TIMEOUT,
        ttl=settings.POKEAPI_TTL,
        cache=caches["default"],
    )


def build_group_service() -> GroupService:
    from access.services import GroupService

    return GroupService(pokeapi=_build_pokeapi_client())


def build_current_user_service() -> CurrentUserService:
    access = AccessClient(base_url=settings.ACCESS_API_URL, timeout=settings.ACCESS_API_TIMEOUT)
    return CurrentUserService(access=access)


def build_pokemon_service() -> PokemonService:
    return PokemonService(pokeapi=_build_pokeapi_client())
