"""HTTP errors shared by both deployables' views (ADR-0004, ADR-0006)."""

from rest_framework.exceptions import APIException


class ServiceUnavailable(APIException):
    """The 503 answer for an `UpstreamUnavailable`.

    The detail is generic on purpose: it must not name the dependency or why it failed.
    """

    status_code = 503
    default_detail = "Service temporarily unavailable."
    default_code = "service_unavailable"
