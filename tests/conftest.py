import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    # Throttle counters and PokeAPI responses live in the cache: without this, one test's state
    # leaks into the next.
    cache.clear()
