from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.exceptions import UpstreamUnavailable
from common.http import ServiceUnavailable
from pokedex.authentication import AccessApiTokenAuthentication, current_user
from pokedex.serializers import (
    PokemonLookupSerializer,
    PokemonSerializer,
    PokemonSummarySerializer,
)
from pokedex.services import PokemonNotFound, PokemonService


class AuthenticatedView(APIView):
    """A route for a user the access API vouches for. `authenticator` and `service` are
    injected by `as_view(...)`, and the only permission is `IsAuthenticated`: who may see which
    Pokemon is a rule of the service, not of a permission class."""

    permission_classes = (IsAuthenticated,)
    # as_view only accepts keywords that already exist as attributes of the class.
    authenticator: AccessApiTokenAuthentication = None  # type: ignore[assignment]
    service: PokemonService = None  # type: ignore[assignment]

    def get_authenticators(self) -> list[BaseAuthentication]:
        return [self.authenticator]

    def handle_exception(self, exc: Exception) -> Response:
        # The one place where service errors become HTTP answers (ADR-0006).
        if isinstance(exc, PokemonNotFound):
            exc = NotFound()
        elif isinstance(exc, UpstreamUnavailable):
            exc = ServiceUnavailable()
        return super().handle_exception(exc)


class PokemonListView(AuthenticatedView):
    def get(self, request: Request) -> Response:
        pokemon = self.service.list_visible(current_user(request))
        return Response(PokemonSummarySerializer(pokemon, many=True).data)


class PokemonDetailView(AuthenticatedView):
    def get(self, request: Request, id_or_name: str) -> Response:
        lookup = PokemonLookupSerializer(data={"id_or_name": id_or_name})
        if not lookup.is_valid():
            # A name that cannot exist is a Pokemon that does not exist: the same plain 404,
            # without a call to PokeAPI.
            raise NotFound
        pokemon = self.service.get_visible(
            current_user(request), lookup.validated_data["id_or_name"]
        )
        return Response(PokemonSerializer(pokemon).data)
