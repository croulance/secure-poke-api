from django.urls import URLPattern, URLResolver, path

from config.container import build_current_user_service, build_pokemon_service
from config.health import healthz
from pokedex.authentication import AccessApiTokenAuthentication
from pokedex.views import PokemonDetailView, PokemonListView

authenticator = AccessApiTokenAuthentication(service=build_current_user_service())
pokemon_service = build_pokemon_service()

urlpatterns: list[URLPattern | URLResolver] = [
    path("healthz", healthz),
    path(
        "api/pokemon/",
        PokemonListView.as_view(authenticator=authenticator, service=pokemon_service),
    ),
    path(
        "api/pokemon/<str:id_or_name>/",
        PokemonDetailView.as_view(authenticator=authenticator, service=pokemon_service),
    ),
]
