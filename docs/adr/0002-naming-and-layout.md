# 0002. Naming and layout

- **Status:** accepted
- **Date:** 2026-12-15
- **Deciders:** Christopher
- **Revision (2026-12-16):** added `common/`, a leaf package for rules both deployables and the clients share (first: `normalize_name`), so no rule is written twice.

## Context
Names are hard to change later. This ADR fixes them before any code is written. It follows ADR-0001 (layered services, two deployables).

## Decision
- **Project / repo name:** `secure-poke-api` (SecurePokeAPI).
- **Django apps (one per deployable):** `access` (auth API) and `pokedex` (pokemon API).
- **Layout:**

```
common/             rules shared by apps and clients (names.py); imports nothing from the project
clients/            HTTP clients, no import from access/pokedex
  pokeapi.py        PokeAPI client (types, pokemon), cached
  access.py         access API client (who am I, groups)
src/
  access/           models.py serializers.py views.py urls.py services.py
                    management/commands/seed_demo_data.py   (reviewer tool, not a feature)
  pokedex/          authentication.py views.py serializers.py urls.py services.py
config/
  settings/         base.py, access.py, pokedex.py, test.py
  urls_access.py    urls_pokedex.py      (wiring, as_view injection)
  container.py      builders that assemble a service and its client from settings
tests/              access/  pokedex/  clients/  common/
docs/               adr/  http/  glossary.md
```

- **Layers and import direction:** views -> services -> clients (and ORM in `access`). `clients/` imports nothing from the apps. `common/` imports nothing from the project. `pokedex` never imports `access`.
- **Names:**
  - services: `<Noun>Service` (`GroupService`, `PokemonService`);
  - clients: `PokeApiClient`, `AccessClient`;
  - DRF authentication class: `AccessApiTokenAuthentication`;
  - views: `<Noun><Action>View`;
  - errors: explicit classes, translated to HTTP in one place.
- **Routes (from the brief):** `access`: `POST /api/login/`, `POST /api/group/<type>/add/`, `POST /api/group/<type>/remove/`, `GET /api/user/me/`. `pokedex`: `GET /api/pokemon/`, `GET /api/pokemon/<id or name>/`.
- **Ubiquitous language:** see `docs/glossary.md`.

## Consequences
- Every new module follows this layout; a light import-linter contract encodes the import direction.
- `src/` and `clients/` both need to be on the Python path (Poetry package configuration); this is settled at setup.

## Access rule on the detail route
- `GET /api/pokemon/<id or name>/` answers **404** both when the Pokemon does not exist and when the user may not see it. The two responses are identical (same status and body), so the API gives no hint about data the user is not allowed to access. A missing or invalid token is still 401 (the authentication class defines `authenticate_header`).
