from django.http import HttpRequest, JsonResponse


def healthz(_request: HttpRequest) -> JsonResponse:
    """Liveness probe: the process is up. No dependency is checked."""
    return JsonResponse({"status": "ok"})
