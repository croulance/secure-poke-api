"""TypeGroup: the database refuses duplicates and malformed names (ADR-0005)."""

import pytest
from django.db import IntegrityError, transaction

from access.models import TypeGroup

pytestmark = pytest.mark.django_db


def test_a_user_can_hold_several_types(alice) -> None:
    TypeGroup.objects.create(user=alice, type_name="fire")
    TypeGroup.objects.create(user=alice, type_name="flying")

    assert alice.type_groups.count() == 2


def test_two_users_can_hold_the_same_type(alice, django_user_model) -> None:
    bob = django_user_model.objects.create_user(username="bob", password="x")
    TypeGroup.objects.create(user=alice, type_name="fire")

    TypeGroup.objects.create(user=bob, type_name="fire")

    assert TypeGroup.objects.filter(type_name="fire").count() == 2


def test_the_same_type_twice_for_one_user_is_refused(alice) -> None:
    TypeGroup.objects.create(user=alice, type_name="fire")

    with pytest.raises(IntegrityError), transaction.atomic():
        TypeGroup.objects.create(user=alice, type_name="fire")


@pytest.mark.parametrize("type_name", ["Fire", "FIRE", " fire", "fire ", ""])
def test_a_name_that_is_not_normalized_is_refused(alice, type_name: str) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        TypeGroup.objects.create(user=alice, type_name=type_name)


def test_deleting_a_user_deletes_their_groups(alice) -> None:
    TypeGroup.objects.create(user=alice, type_name="fire")

    alice.delete()

    assert not TypeGroup.objects.exists()
