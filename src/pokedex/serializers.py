from rest_framework import serializers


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
