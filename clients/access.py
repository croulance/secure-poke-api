"""Typed client for the access API, seen from `pokedex` (ADR-0001, ADR-0003).

It asks the access API who a token belongs to, and nothing else. It returns the parts of the
`GET /api/user/me/` answer that we use. It knows nothing about the apps.
"""

from dataclasses import dataclass
from typing import ClassVar

import httpx


class AccessError(Exception):
    """Base class for everything this client raises."""


class AccessInvalidToken(AccessError):
    """The access API refused the token (401). The caller is not who they claim to be."""


class AccessUnavailable(AccessError):
    """The access API cannot give a usable answer: timeout, connection error, any status other
    than 200 and 401, or a payload that does not parse. Never a reason to refuse the caller:
    callers turn it into a 503 (ADR-0003)."""


@dataclass(frozen=True)
class CurrentUser:
    """The authenticated user and their groups, as `GET /api/user/me/` returns them (glossary).

    It is what DRF puts in `request.user` for `pokedex`, which has no user model of its own.
    """

    id: int
    username: str
    email: str
    groups: tuple[str, ...]
    # DRF's `IsAuthenticated` reads this attribute: the object is only built for a valid token.
    is_authenticated: ClassVar[bool] = True


class AccessClient:
    def __init__(self, base_url: str, timeout: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def get_current_user(self, token: str) -> CurrentUser:
        """`GET /api/user/me/` with `Authorization: Token <token>`.

        - 200 with the expected shape: the `CurrentUser`.
        - 401: raise `AccessInvalidToken`.
        - Anything else (timeout, connection error, another status, a payload that is not the
          shape we expect): raise `AccessUnavailable`.
        - Nothing is cached: a deactivated user must lose access on their next request.
        - Never put the token in an exception message or a log.
        """
        headers = {"Authorization": f"Token {token}"}
        with httpx.Client(base_url=self._base_url, timeout=self._timeout) as client:
            payload = self._get_json(client, "/api/user/me/", headers=headers)
        return self._parse_current_user(payload)

    @staticmethod
    def _get_json(client: httpx.Client, path: str, headers: dict[str, str]) -> dict[str, object]:
        try:
            response = client.get(path, headers=headers)
        except httpx.HTTPError as err:
            raise AccessUnavailable(f"request failed: {type(err).__name__}") from err
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise AccessInvalidToken("the access API refused the credentials")
        if response.status_code != httpx.codes.OK:
            raise AccessUnavailable(f"unexpected status {response.status_code}")
        try:
            payload = response.json()
        except ValueError as err:
            raise AccessUnavailable("response is not JSON") from err
        if not isinstance(payload, dict):
            raise AccessUnavailable("response is not a JSON object")
        return payload

    @staticmethod
    def _parse_current_user(payload: dict[str, object]) -> CurrentUser:
        user_id = payload.get("id")
        username = payload.get("username")
        email = payload.get("email")
        groups = payload.get("groups")
        # bool is an int subclass: `true` must not pass as an id.
        if not isinstance(user_id, int) or isinstance(user_id, bool):
            raise AccessUnavailable("`id` is missing or not an integer")
        if not isinstance(username, str):
            raise AccessUnavailable("`username` is missing or not a string")
        if not isinstance(email, str):  # an empty string is valid: the admin does not require one
            raise AccessUnavailable("`email` is missing or not a string")
        if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
            raise AccessUnavailable("`groups` is missing or not a list of strings")
        return CurrentUser(id=user_id, username=username, email=email, groups=tuple(groups))
