from rest_framework import serializers


class PokemonLookupSerializer(serializers.Serializer):
    """What `GET /api/pokemon/<id or name>/` may ask for, checked before PokeAPI is called.

    PokeAPI spells every Pokemon name with lowercase letters, digits and hyphens (the longest
    of the 1351 names is 27 characters), and an id is digits. Uppercase is accepted because the
    client normalizes it. `\\Z` and not `$`, which would let a trailing newline through.
    """

    id_or_name = serializers.RegexField(r"^[A-Za-z0-9-]{1,64}\Z")


class PokemonSummarySerializer(serializers.Serializer):
    """A line of the list: `id` and `name` only (ADR-0003)."""

    id = serializers.IntegerField()
    name = serializers.CharField()


class PokemonSerializer(serializers.Serializer):
    """The details of one Pokemon. `types` is the list of its type names."""

    id = serializers.IntegerField()
    name = serializers.CharField()
    height = serializers.IntegerField()
    weight = serializers.IntegerField()
    types = serializers.ListField(child=serializers.CharField(), source="type_names")
