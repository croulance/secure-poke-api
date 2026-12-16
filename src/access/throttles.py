from rest_framework.throttling import AnonRateThrottle


class LoginAnonRateThrottle(AnonRateThrottle):
    scope: str = "login"
