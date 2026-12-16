"""The base view turns domain exceptions into HTTP answers (ADR-0006), whatever the service does."""

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from access.services import UnknownType
from access.views import GroupAddView
from common.exceptions import UpstreamUnavailable

pytestmark = pytest.mark.django_db


class FailingService:
    """A service whose `add` always raises the given exception."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def add(self, user, type_name):
        raise self.error


def post_add(alice, error: Exception):
    view = GroupAddView.as_view(service=FailingService(error))
    request = APIRequestFactory().post("/api/group/fire/add/")
    force_authenticate(request, user=alice)
    return view(request, type_name="fire")


def test_an_unknown_type_is_a_plain_404(alice) -> None:
    response = post_add(alice, UnknownType())

    assert response.status_code == 404
    assert response.data == {"detail": "Not found."}


def test_an_unavailable_upstream_is_a_generic_503(alice) -> None:
    response = post_add(alice, UpstreamUnavailable("PokeAPI timed out: secret details"))

    assert response.status_code == 503
    assert response.data == {"detail": "Service temporarily unavailable."}


def test_any_other_error_is_not_swallowed(alice) -> None:
    with pytest.raises(ValueError):
        post_add(alice, ValueError("a bug"))
