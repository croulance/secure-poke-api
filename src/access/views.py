from typing import cast

from django.contrib.auth.models import User
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from access.serializers import UserSerializer
from access.services import GroupService, UnknownType
from common.exceptions import UpstreamUnavailable
from common.http import ServiceUnavailable


class AuthenticatedView(APIView):
    """A route for a logged-in user. `service` is injected by `as_view(service=...)`."""

    authentication_classes = (TokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    service: GroupService = None  # type: ignore[assignment]  # as_view needs the attribute to exist

    def handle_exception(self, exc: Exception) -> Response:
        # The one place where service errors become HTTP answers (ADR-0006).
        if isinstance(exc, UnknownType):
            exc = NotFound()
        elif isinstance(exc, UpstreamUnavailable):
            exc = ServiceUnavailable()
        return super().handle_exception(exc)

    @staticmethod
    def user_response(user: User, groups: list[str]) -> Response:
        body = {"id": user.id, "username": user.username, "email": user.email, "groups": groups}
        return Response(UserSerializer(body).data)


def current_user(request: Request) -> User:
    # `IsAuthenticated` has already refused anonymous callers.
    return cast(User, request.user)


class MeView(AuthenticatedView):
    def get(self, request: Request) -> Response:
        user = current_user(request)
        return self.user_response(user, self.service.groups_of(user))


class GroupAddView(AuthenticatedView):
    def post(self, request: Request, type_name: str) -> Response:
        user = current_user(request)
        return self.user_response(user, self.service.add(user, type_name))


class GroupRemoveView(AuthenticatedView):
    def post(self, request: Request, type_name: str) -> Response:
        user = current_user(request)
        return self.user_response(user, self.service.remove(user, type_name))
