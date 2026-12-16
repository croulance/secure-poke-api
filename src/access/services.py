import logging

from django.contrib.auth.models import User

from access.models import TypeGroup
from clients.pokeapi import PokeApiClient, PokeApiUnavailable
from common.exceptions import UpstreamUnavailable
from common.names import normalize_name

logger = logging.getLogger(__name__)


class UnknownType(Exception):
    """The name is not a type PokeAPI lists."""


class GroupService:
    """Groups: which types a user belongs to (ADR-0005). Stateless and thread-safe."""

    def __init__(self, pokeapi: PokeApiClient) -> None:
        self._pokeapi = pokeapi

    def available_types(self) -> list[str]:
        """Every type PokeAPI lists, sorted: the valid names for a group."""
        try:
            return sorted(self._pokeapi.get_types())
        except PokeApiUnavailable as err:
            logger.warning("upstream.unavailable upstream=pokeapi reason=%s", err)
            raise UpstreamUnavailable("PokeAPI is unavailable") from err

    def _is_listed(self, type_name: str) -> bool:
        return type_name in self.available_types()

    def groups_of(self, user: User) -> list[str]:
        """The user's groups, sorted by name."""
        names = TypeGroup.objects.filter(user=user).values_list("type_name", flat=True)
        return sorted(names)

    def add(self, user: User, type_name: str) -> list[str]:
        """Add `user` to the group `type_name`; return their groups, sorted.

        - The name is normalized (`common.names.normalize_name`) before anything else.
        - It must be a type PokeAPI lists (`get_types()`), including `unknown` and `shadow`.
          Otherwise raise `UnknownType`: nothing stored.
        - `PokeApiUnavailable` becomes `common.exceptions.UpstreamUnavailable`: nothing stored.
        - Idempotent: adding a group the user already has is not an error, and two racing
          requests must not fail. The unique constraint is the guard; do not check-then-insert.
        """
        type_name = normalize_name(type_name)
        if not self._is_listed(type_name):
            raise UnknownType
        TypeGroup.objects.get_or_create(user=user, type_name=type_name)
        return self.groups_of(user)

    def remove(self, user: User, type_name: str) -> list[str]:
        """Remove `user` from `type_name`; return their groups, sorted.

        - The name is normalized first.
        - Never calls PokeAPI: a user can always drop a group, even one PokeAPI no longer
          lists, and even when PokeAPI is down.
        - Removing a group the user does not have is not an error.
        """
        type_name = normalize_name(type_name)
        TypeGroup.objects.filter(user=user, type_name=type_name).delete()
        return self.groups_of(user)
