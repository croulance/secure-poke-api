from django.contrib import admin
from django.urls import URLPattern, URLResolver, path
from rest_framework.authtoken.views import ObtainAuthToken

from access.throttles import LoginAnonRateThrottle
from access.views import GroupAddView, GroupRemoveView, MeView
from config.container import build_group_service
from config.health import healthz

group_service = build_group_service()

urlpatterns: list[URLPattern | URLResolver] = [
    path("healthz", healthz),
    path("admin/", admin.site.urls),
    path(
        "api/login/",
        ObtainAuthToken.as_view(
            throttle_classes=(LoginAnonRateThrottle,),
            authentication_classes=(),
        ),
    ),
    path("api/group/<str:type_name>/add/", GroupAddView.as_view(service=group_service)),
    path("api/group/<str:type_name>/remove/", GroupRemoveView.as_view(service=group_service)),
    path("api/user/me/", MeView.as_view(service=group_service)),
]
