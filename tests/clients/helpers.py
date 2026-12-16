import httpx
from respx import Route


def answer_with(route: Route, outcome: httpx.Response | Exception) -> None:
    """Make the route fail the way `outcome` says: raise it, or return it."""
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)
