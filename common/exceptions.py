"""Errors shared by both deployables' services. No framework import: views translate them."""


class UpstreamUnavailable(Exception):
    """A dependency (PokeAPI, or the access API seen from `pokedex`) cannot answer."""
