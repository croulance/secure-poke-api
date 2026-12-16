"""Typed client for the public PokeAPI (https://pokeapi.co/docs/v2).

Methods map to endpoints and return the parts of each response that we use, named as PokeAPI
names them (a type's `name`, a Pokemon's `id`, `height`...). Our own rules live in the services,
not here. It knows nothing about the apps (ADR-0001).
"""

import re
from dataclasses import dataclass
from urllib.parse import quote, urlparse

import httpx
from django.core.cache import BaseCache

from common.names import normalize_name

_TYPES_CACHE_KEY = "pokeapi:types"
_POKEMON_CACHE_KEY = "pokeapi:pokemon:{}"
_TYPE_POKEMON_CACHE_KEY = "pokeapi:type-pokemon:{}"
# The id is the last path segment of a Pokemon URL, e.g. ".../pokemon/6/".
_POKEMON_URL_PATH = re.compile(r"/pokemon/(\d+)/?$", re.ASCII)
# PokeAPI pages by 20 by default; a larger page keeps the usual case to a single request.
_PAGE_SIZE = 100


class PokeApiError(Exception):
    """Base class for everything this client raises."""


class PokeApiUnavailable(PokeApiError):
    """PokeAPI cannot give a usable answer: timeout, connection error, an error status, or a
    payload that does not parse. Callers turn it into a 503 (ADR-0004)."""


class PokeApiNotFound(PokeApiError):
    """PokeAPI answered that the requested resource does not exist. Not an outage: it is a
    valid answer, so it deliberately does not derive from `PokeApiUnavailable`."""


@dataclass(frozen=True)
class Pokemon:
    """The parts of PokeAPI's `GET /pokemon/<id or name>` that we use."""

    id: int
    name: str
    height: int
    weight: int
    type_names: tuple[str, ...]


@dataclass(frozen=True)
class PokemonSummary:
    """A Pokemon as listed under a type: its id (read from its URL) and its name."""

    id: int
    name: str


class PokeApiClient:
    def __init__(self, base_url: str, timeout: float, ttl: int, cache: BaseCache) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._ttl = ttl
        self._cache = cache

    def get_types(self) -> frozenset[str]:
        """`GET /type`: the name of every type, however many pages PokeAPI splits them into.

        - The result is cached for `ttl` seconds in Django's cache; failures are never cached.
        - Raises `PokeApiUnavailable` on a timeout, a connection error, a non-200 status or a
          payload that is not the shape we expect. Never returns partial data.
        """
        cached = self._cache.get(_TYPES_CACHE_KEY)
        if isinstance(cached, frozenset):
            return cached

        type_names = self._fetch_all_type_names()
        self._cache.set(_TYPES_CACHE_KEY, type_names, self._ttl)
        return type_names

    def get_pokemon(self, name: str) -> Pokemon:
        """`GET /pokemon/<id or name>`.

        - `name` is normalized first, so every spelling of it shares one cache entry.
        - The result is cached for `ttl` seconds; failures and missing Pokemon are never cached.
        - Raises `PokeApiNotFound` when PokeAPI says the Pokemon does not exist, and
          `PokeApiUnavailable` for any other failure or a payload of an unexpected shape.
        """
        name = normalize_name(name)
        key = _POKEMON_CACHE_KEY.format(name)
        cached = self._cache.get(key)
        if isinstance(cached, Pokemon):
            return cached

        pokemon = self._fetch_pokemon(name)
        self._cache.set(key, pokemon, self._ttl)
        return pokemon

    def get_type_pokemon(self, type_name: str) -> tuple[PokemonSummary, ...]:
        """`GET /type/<name>`: the Pokemon of one type, in PokeAPI's order.

        - `type_name` is normalized first, so every spelling of it shares one cache entry.
        - The result is cached for `ttl` seconds; failures and missing types are never cached.
        - Raises `PokeApiNotFound` when PokeAPI says the type does not exist, and
          `PokeApiUnavailable` for any other failure or a payload of an unexpected shape.
        """
        type_name = normalize_name(type_name)
        key = _TYPE_POKEMON_CACHE_KEY.format(type_name)
        cached = self._cache.get(key)
        if isinstance(cached, tuple):
            return cached

        pokemon = self._parse_type_pokemon(self._get_resource("type", type_name))
        self._cache.set(key, pokemon, self._ttl)
        return pokemon

    def _fetch_pokemon(self, name: str) -> Pokemon:
        return self._parse_pokemon(self._get_resource("pokemon", name))

    def _get_resource(self, collection: str, name: str) -> dict[str, object]:
        # `name` comes from a client: quoting keeps a "/" inside the one path segment.
        path = f"/{collection}/{quote(name, safe='')}"
        with httpx.Client(base_url=self._base_url, timeout=self._timeout) as client:
            return self._get_json(client, path, {}, missing_is_expected=True)

    def _fetch_all_type_names(self) -> frozenset[str]:
        type_names: set[str] = set()
        offset = 0
        # One client for all pages so they share a connection; it is not kept between calls
        # because the cache makes this path rare.
        with httpx.Client(base_url=self._base_url, timeout=self._timeout) as client:
            while True:
                payload = self._get_json(client, "/type", {"limit": _PAGE_SIZE, "offset": offset})
                page = self._parse_type_names(payload)
                type_names.update(page)
                if payload.get("next") is None:
                    return frozenset(type_names)
                if not page:
                    # `next` set on an empty page would loop forever: treat it as malformed.
                    raise PokeApiUnavailable("PokeAPI announced another page but sent no results")
                # Our own offset, never the `next` URL: we do not follow links the upstream sends.
                offset += len(page)

    @staticmethod
    def _get_json(
        client: httpx.Client,
        path: str,
        params: dict[str, int],
        missing_is_expected: bool = False,
    ) -> dict[str, object]:
        try:
            response = client.get(path, params=params)
        except httpx.HTTPError as err:
            raise PokeApiUnavailable(f"request failed: {type(err).__name__}") from err
        if missing_is_expected and response.status_code == httpx.codes.NOT_FOUND:
            raise PokeApiNotFound("resource does not exist")
        if response.status_code != httpx.codes.OK:
            raise PokeApiUnavailable(f"unexpected status {response.status_code}")
        try:
            payload = response.json()
        except ValueError as err:
            raise PokeApiUnavailable("response is not JSON") from err
        if not isinstance(payload, dict):
            raise PokeApiUnavailable("response is not a JSON object")
        return payload

    @staticmethod
    def _parse_int(payload: dict[str, object], key: str) -> int:
        value = payload.get(key)
        # bool is an int subclass: `true` must not pass as a number.
        if not isinstance(value, int) or isinstance(value, bool):
            raise PokeApiUnavailable(f"`{key}` is missing or not an integer")
        return value

    @staticmethod
    def _parse_type_names(payload: dict[str, object]) -> list[str]:
        results = payload.get("results")
        if not isinstance(results, list):
            raise PokeApiUnavailable("`results` is missing or not a list")
        type_names: list[str] = []
        for entry in results:
            name = entry.get("name") if isinstance(entry, dict) else None
            if not isinstance(name, str):
                raise PokeApiUnavailable("a result has no usable `name`")
            type_names.append(name)
        return type_names

    @classmethod
    def _parse_pokemon(cls, payload: dict[str, object]) -> Pokemon:
        name, entries = payload.get("name"), payload.get("types")
        if not isinstance(name, str):
            raise PokeApiUnavailable("`name` is missing or not a string")
        if not isinstance(entries, list):
            raise PokeApiUnavailable("`types` is missing or not a list")
        type_names: list[str] = []
        for entry in entries:
            type_resource = entry.get("type") if isinstance(entry, dict) else None
            type_name = type_resource.get("name") if isinstance(type_resource, dict) else None
            if not isinstance(type_name, str):
                raise PokeApiUnavailable("a type entry has no usable name")
            type_names.append(type_name)
        return Pokemon(
            id=cls._parse_int(payload, "id"),
            name=name,
            height=cls._parse_int(payload, "height"),
            weight=cls._parse_int(payload, "weight"),
            type_names=tuple(type_names),
        )

    @staticmethod
    def _parse_type_pokemon(payload: dict[str, object]) -> tuple[PokemonSummary, ...]:
        entries = payload.get("pokemon")
        if not isinstance(entries, list):
            raise PokeApiUnavailable("`pokemon` is missing or not a list")
        summaries: list[PokemonSummary] = []
        for entry in entries:
            resource = entry.get("pokemon") if isinstance(entry, dict) else None
            name = resource.get("name") if isinstance(resource, dict) else None
            url = resource.get("url") if isinstance(resource, dict) else None
            if not isinstance(name, str) or not isinstance(url, str):
                raise PokeApiUnavailable("a type entry has no usable Pokemon `name` and `url`")
            match = _POKEMON_URL_PATH.search(urlparse(url).path)
            if match is None:
                raise PokeApiUnavailable("a Pokemon URL does not end with its id")
            summaries.append(PokemonSummary(id=int(match.group(1)), name=name))
        return tuple(summaries)
