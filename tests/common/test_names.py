"""normalize_name: the one rule for spelling a PokeAPI name (Pokemon or type)."""

import pytest

from common.names import normalize_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("charizard", "charizard"), ("Charizard", "charizard"), ("  MR-MIME ", "mr-mime"), ("6", "6")],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected
