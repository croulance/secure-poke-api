from django.conf import settings
from django.db import models
from django.db.models.functions import Lower, Trim


class TypeGroup(models.Model):
    """A group of a user: the Pokemon type they belong to, named after it (ADR-0005)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="type_groups"
    )
    type_name = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "type_name"], name="one_group_per_user_and_type"
            ),
            # The database refuses what `normalize_name` would change, whatever the entry point.
            models.CheckConstraint(
                condition=models.Q(type_name=Lower(Trim("type_name"))) & ~models.Q(type_name=""),
                name="type_name_is_normalized",
            ),
        ]

    def __str__(self) -> str:
        return self.type_name
