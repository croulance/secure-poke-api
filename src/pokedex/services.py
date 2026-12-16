import logging

from clients.access import AccessClient, AccessInvalidToken, AccessUnavailable, CurrentUser
from clients.pokeapi import (
    PokeApiClient,
    PokeApiNotFound,
    PokeApiUnavailable,
    Pokemon,
    PokemonSummary,
)
from common.exceptions import UpstreamUnavailable

logger = logging.getLogger(__name__)


class InvalidToken(Exception):
    """The access API does not recognise the token."""


class CurrentUserService:
    """Who is calling `pokedex`, according to the access API. Stateless and thread-safe."""

    def __init__(self, access: AccessClient) -> None:
        self._access = access

    def authenticate(self, token: str) -> CurrentUser:
        """The user that `token` belongs to, with their groups.

        - `AccessInvalidToken` becomes `InvalidToken`: the caller is not who they claim to be.
        - `AccessUnavailable` becomes `common.exceptions.UpstreamUnavailable`: an access API
          problem is never a reason to refuse a caller (ADR-0003).
        - Nothing is cached: a deactivated user must lose access on their next request.
        - The token appears in no exception message.
        """
        try:
            return self._access.get_current_user(token)
        except AccessInvalidToken as e:
            raise InvalidToken from e
        except AccessUnavailable as e:
            # An error, not a warning: every request to pokedex fails while this lasts.
            logger.error("upstream.unavailable upstream=access reason=%s", e)
            raise UpstreamUnavailable from e


class PokemonNotFound(Exception):
    """The Pokemon does not exist, or the user may not see it.

    One exception for both on purpose: the two 404 answers must be identical (ADR-0002).
    """


class PokemonService:
    """Which Pokemon a user may see, from their groups. Stateless and thread-safe."""

    def __init__(self, pokeapi: PokeApiClient) -> None:
        self._pokeapi = pokeapi

    def list_visible(self, user: CurrentUser) -> list[PokemonSummary]:
        """The Pokemon of every group of `user`, each once, sorted by id.

        - A Pokemon with several types is listed once, whichever of its types matched.
        - A group whose type PokeAPI no longer knows (`PokeApiNotFound`) is skipped, so one dead
          group does not break the whole list.
        - `PokeApiUnavailable` becomes `common.exceptions.UpstreamUnavailable`: never a partial
          list.
        - Only the user's own groups are looked up: no group, no PokeAPI call.
        """
        pokemons: set[PokemonSummary] = set()
        for g in user.groups:
            try:
                pokemons.update(set(self._pokeapi.get_type_pokemon(g)))
            except PokeApiNotFound:
                continue
            except PokeApiUnavailable as e:
                logger.warning("upstream.unavailable upstream=pokeapi reason=%s", e)
                raise UpstreamUnavailable from e

        return sorted(list(pokemons), key=lambda p: p.id)

    def get_visible(self, user: CurrentUser, id_or_name: str) -> Pokemon:
        """The Pokemon `id_or_name`, if `user` may see it.

        - Visible means at least one of its `type_names` is one of the user's groups.
        - A missing Pokemon (`PokeApiNotFound`) and a hidden one both raise `PokemonNotFound`,
          with no message: nothing tells them apart.
        - `PokeApiUnavailable` becomes `common.exceptions.UpstreamUnavailable`.
        - The name is passed to the client as it came: normalizing it is the client's job.
        """
        try:
            pokemon = self._pokeapi.get_pokemon(id_or_name)
        except PokeApiNotFound as e:
            raise PokemonNotFound from e
        except PokeApiUnavailable as e:
            logger.warning("upstream.unavailable upstream=pokeapi reason=%s", e)
            raise UpstreamUnavailable from e
        if not set(pokemon.type_names) & set(user.groups):
            raise PokemonNotFound
        return pokemon
