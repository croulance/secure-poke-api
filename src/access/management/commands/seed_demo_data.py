"""Fill the access database with demo users and groups, to try both APIs with realistic data.

    python manage.py seed_demo_data --password <password> [--users 50] [--max-groups 5] [--seed 1]

It creates three scenario users and resets them to their documented groups on every run, so a
manual test knows what to expect, and N numbered users with a random but repeatable set of groups
that is only ever added to. Groups go through `GroupService`: they get the real rules (a type
PokeAPI lists, normalized, never twice). Running it again is safe.
"""

import random
from argparse import ArgumentParser
from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from access.models import TypeGroup
from access.services import UnknownType
from common.exceptions import UpstreamUnavailable
from config.container import build_group_service

# name -> the groups it holds; None means every type PokeAPI lists
SCENARIOS: tuple[tuple[str, tuple[str, ...] | None], ...] = (
    ("demo-no-groups", ()),
    ("demo-fire-flying", ("fire", "flying")),
    ("demo-all-types", None),
)


class Command(BaseCommand):
    help = "Create demo users with groups (the three scenario users and N numbered ones)."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--password",
            required=True,
            help="Password of every demo user. Required: no default password is ever created.",
        )
        parser.add_argument("--users", type=int, default=50, help="Numbered users (default 50).")
        parser.add_argument(
            "--max-groups", type=int, default=5, help="Most groups a numbered user may hold (5)."
        )
        parser.add_argument(
            "--seed", type=int, default=1, help="Same seed, same groups for the same user (1)."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        users, max_groups = options["users"], options["max_groups"]
        if users < 0 or max_groups < 0:
            raise CommandError("--users and --max-groups cannot be negative.")
        if not options["password"].strip():
            raise CommandError("--password cannot be blank.")

        service = build_group_service()
        try:
            types = service.available_types()  # first, so a PokeAPI outage creates nothing
        except UpstreamUnavailable as err:
            raise CommandError("PokeAPI is unavailable: nothing was created.") from err

        plan: list[tuple[str, list[str]]] = [
            (name, list(types) if groups is None else list(groups)) for name, groups in SCENARIOS
        ]
        for number in range(1, users + 1):
            # One generator per user: raising --users leaves the earlier users unchanged.
            rng = random.Random(options["seed"] * 1_000_003 + number)
            count = rng.randint(0, min(max_groups, len(types)))
            plan.append((f"demo-user-{number:03d}", sorted(rng.sample(types, count))))

        user_model = get_user_model()
        hashed = make_password(options["password"])  # one hash, not one per user: it is slow
        scenario_names = {name for name, _ in SCENARIOS}
        created = 0
        try:
            # All or nothing: adding a group asks PokeAPI again once its cache has expired, so a
            # failure can come after some users exist.
            with transaction.atomic():
                for username, groups in plan:
                    user, was_created = user_model.objects.get_or_create(
                        username=username,
                        defaults={"email": f"{username}@example.com", "password": hashed},
                    )
                    created += was_created
                    for type_name in groups:
                        service.add(user, type_name)
                    if username in scenario_names:
                        # Adding alone would let a manual edit stick, and a scenario user must
                        # hold exactly its documented groups. Numbered users are only added to.
                        TypeGroup.objects.filter(user=user).exclude(type_name__in=groups).delete()
        except (UpstreamUnavailable, UnknownType) as err:
            raise CommandError(f"Seeding failed, nothing was kept: {err!r}") from err

        names = [username for username, _ in plan]
        total = TypeGroup.objects.filter(user__username__in=names).count()
        self.stdout.write(
            f"Users: {created} created, {len(plan) - created} already there. "
            f"Groups held by demo users: {total}."
        )
        self.stdout.write(
            "Log in with the password you gave, for example as demo-fire-flying "
            "(fire, flying), demo-no-groups (none), demo-all-types (every type)"
            + "".join(f", demo-user-{n:03d}" for n in range(1, min(users, 2) + 1))
            + "."
        )
