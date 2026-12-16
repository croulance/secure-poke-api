from typing import cast

from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request

from clients.access import CurrentUser
from common.exceptions import UpstreamUnavailable
from common.http import ServiceUnavailable
from pokedex.services import CurrentUserService, InvalidToken


class AccessApiTokenAuthentication(TokenAuthentication):
    """DRF authentication through the access API (ADR-0001, ADR-0003).

    It inherits DRF's own parsing of `Authorization: Token <key>`: no header or another scheme
    leaves the caller anonymous, a malformed header is refused, and `authenticate_header` makes a
    refusal a 401 instead of a 403. Only the lookup of the key is ours: `pokedex` has no token
    table, so it asks the access API through the injected service.
    """

    def __init__(self, service: CurrentUserService) -> None:
        self._service = service

    def authenticate_credentials(self, key: str) -> tuple[CurrentUser, str]:  # type: ignore[override]
        """Return `(current_user, key)`, which DRF stores as `request.user` and `request.auth`.

        - `InvalidToken` becomes `rest_framework.exceptions.AuthenticationFailed("Invalid token.")`.
        - `UpstreamUnavailable` becomes `common.http.ServiceUnavailable` (503): an access API
          problem is never a 401.
        - The key appears in no exception message.
        """
        try:
            user = self._service.authenticate(key)
        except InvalidToken as e:
            raise AuthenticationFailed("Invalid token.") from e
        except UpstreamUnavailable as e:
            raise ServiceUnavailable from e

        return user, key


def current_user(request: Request) -> CurrentUser:
    """The user `AccessApiTokenAuthentication` put in `request.user`.

    `IsAuthenticated` has already refused anonymous callers by the time a view calls this.
    """
    return cast(CurrentUser, request.user)
