"""seed_demo_data: fills the access database with demo users and their groups."""

import io
import re

import httpx
import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.core.management import call_command
from django.core.management.base import CommandError
from respx import MockRouter

from access.models import TypeGroup

pytestmark = pytest.mark.django_db

User = get_user_model()
TYPES = ["fire", "flying", "grass", "poison", "water"]
PASSWORD = "demo-pass"


@pytest.fixture
def pokeapi(respx_mock: MockRouter):
    base = settings.POKEAPI_BASE_URL.rstrip("/")
    route = respx_mock.get(url__regex=rf"^{re.escape(base)}/type(\?.*)?$")
    route.mock(
        return_value=httpx.Response(
            200,
            json={
                "next": None,
                "results": [
                    {"name": n, "url": f"{base}/type/{i}/"} for i, n in enumerate(TYPES, 1)
                ],
            },
        )
    )
    return route


def seed(**options) -> str:
    out = io.StringIO()
    call_command("seed_demo_data", password=PASSWORD, stdout=out, **options)
    return out.getvalue()


def groups(username: str) -> list[str]:
    rows = TypeGroup.objects.filter(user__username=username)
    return sorted(rows.values_list("type_name", flat=True))


def random_users() -> list[str]:
    names = User.objects.filter(username__startswith="demo-user-").values_list(
        "username", flat=True
    )
    return sorted(names)


# ---- the three scenario users: fixed, so a manual test knows what to expect ----


def test_the_scenario_users_have_known_groups(pokeapi) -> None:
    seed(users=0)

    assert groups("demo-no-groups") == []
    assert groups("demo-fire-flying") == ["fire", "flying"]
    assert groups("demo-all-types") == TYPES


def test_a_scenario_user_goes_back_to_its_documented_groups(pokeapi) -> None:
    seed(users=0)
    for username in ("demo-fire-flying", "demo-no-groups"):
        TypeGroup.objects.create(user=User.objects.get(username=username), type_name="water")
    TypeGroup.objects.filter(user__username="demo-all-types", type_name="fire").delete()

    seed(users=0)

    assert groups("demo-fire-flying") == ["fire", "flying"]
    assert groups("demo-no-groups") == []
    assert groups("demo-all-types") == TYPES


def test_numbered_users_keep_the_groups_they_were_given(pokeapi) -> None:
    seed(users=1)
    user = User.objects.get(username="demo-user-001")
    TypeGroup.objects.get_or_create(user=user, type_name="water")
    before = groups("demo-user-001")

    seed(users=1)

    assert groups("demo-user-001") == before


def test_zero_random_users_leaves_only_the_scenario_users(pokeapi) -> None:
    seed(users=0)

    assert sorted(User.objects.values_list("username", flat=True)) == [
        "demo-all-types",
        "demo-fire-flying",
        "demo-no-groups",
    ]


# ---- the random users ----


def test_it_creates_the_requested_number_of_numbered_users(pokeapi) -> None:
    seed(users=12)

    assert random_users() == [f"demo-user-{i:03d}" for i in range(1, 13)]


def test_every_demo_user_can_log_in_with_the_given_password(pokeapi) -> None:
    seed(users=3)

    assert all(u.check_password(PASSWORD) for u in User.objects.all())


def test_random_groups_are_real_types_and_never_more_than_the_maximum(pokeapi) -> None:
    seed(users=40, max_groups=2)

    for username in random_users():
        assert set(groups(username)) <= set(TYPES)
        assert len(groups(username)) <= 2


def test_the_random_users_are_varied(pokeapi) -> None:
    seed(users=40, max_groups=4)

    sizes = {len(groups(username)) for username in random_users()}

    assert len(sizes) > 2  # not everyone holds the same number of groups
    assert 0 in sizes  # some users hold none, which is a case worth testing


def test_a_maximum_of_zero_gives_random_users_no_groups(pokeapi) -> None:
    seed(users=5, max_groups=0)

    assert all(groups(username) == [] for username in random_users())


def test_a_maximum_above_the_number_of_types_is_capped(pokeapi) -> None:
    seed(users=10, max_groups=50)

    assert all(len(groups(username)) <= len(TYPES) for username in random_users())


# ---- repeatable and safe to run again ----


def test_the_same_seed_gives_the_same_groups(pokeapi) -> None:
    seed(users=15, seed=7)
    first = {username: groups(username) for username in random_users()}
    User.objects.all().delete()

    seed(users=15, seed=7)

    assert {username: groups(username) for username in random_users()} == first


def test_raising_the_number_of_users_does_not_change_the_earlier_ones(pokeapi) -> None:
    seed(users=8)
    before = {username: groups(username) for username in random_users()}

    seed(users=20)

    assert all(groups(username) == before[username] for username in before)
    assert len(random_users()) == 20


def test_running_it_twice_creates_nothing_new(pokeapi) -> None:
    seed(users=10)
    users, memberships = User.objects.count(), TypeGroup.objects.count()

    seed(users=10)

    assert (User.objects.count(), TypeGroup.objects.count()) == (users, memberships)


def test_an_existing_user_keeps_their_password(pokeapi) -> None:
    User.objects.create_user("demo-user-001", password="their-own-password")

    seed(users=2)

    assert User.objects.get(username="demo-user-001").check_password("their-own-password")


# ---- what can go wrong ----


def test_the_password_is_required() -> None:
    with pytest.raises(CommandError, match="--password"):
        call_command("seed_demo_data")


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_password_is_refused(pokeapi, blank) -> None:
    with pytest.raises(CommandError, match="password"):
        call_command("seed_demo_data", password=blank, stdout=io.StringIO())

    assert User.objects.count() == 0


@pytest.mark.parametrize("option", [{"users": -1}, {"max_groups": -1}])
def test_negative_numbers_are_refused(pokeapi, option) -> None:
    with pytest.raises(CommandError):
        seed(**option)

    assert User.objects.count() == 0


def test_when_pokeapi_is_down_it_stops_before_creating_anything(respx_mock: MockRouter) -> None:
    base = settings.POKEAPI_BASE_URL.rstrip("/")
    respx_mock.get(url__regex=rf"^{re.escape(base)}/type").mock(side_effect=httpx.ConnectError("x"))

    with pytest.raises(CommandError, match="PokeAPI"):
        seed(users=5)

    assert User.objects.count() == 0


def test_a_failure_partway_through_creates_nothing(respx_mock: MockRouter, settings) -> None:
    settings.POKEAPI_TTL = 0  # no cache: every group added asks PokeAPI again
    caches["default"].clear()
    base = settings.POKEAPI_BASE_URL.rstrip("/")
    listing = httpx.Response(
        200,
        json={
            "next": None,
            "results": [{"name": n, "url": f"{base}/type/{i}/"} for i, n in enumerate(TYPES, 1)],
        },
    )
    # The first lookup (the command's own) works; the one made while adding a group does not.
    respx_mock.get(url__regex=rf"^{re.escape(base)}/type").mock(
        side_effect=[listing, httpx.ConnectError("x")]
    )

    with pytest.raises(CommandError, match="nothing was kept"):
        seed(users=5)

    assert User.objects.count() == 0
    assert TypeGroup.objects.count() == 0


def test_it_tells_how_to_log_in(pokeapi) -> None:
    output = seed(users=2)

    assert "demo-fire-flying" in output
    assert "demo-user-001" in output


def test_it_only_names_numbered_users_that_exist(pokeapi) -> None:
    assert "demo-user-001" not in seed(users=0)

    output = seed(users=1)

    assert "demo-user-001" in output
    assert "demo-user-002" not in output
