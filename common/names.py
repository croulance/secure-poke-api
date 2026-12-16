"""Rules about names that both deployables and the clients share (ADR-0002)."""


def normalize_name(raw: str) -> str:
    """The canonical spelling of a PokeAPI name (Pokemon or type): PokeAPI's are lowercase.

    The one place this rule lives. Code that looks a name up, or compares a user-supplied name
    with PokeAPI's names (for example a type), calls it instead of re-implementing it.
    """
    return raw.strip().lower()
