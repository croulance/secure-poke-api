# 0003. Stack and tooling

- **Status:** accepted
- **Date:** 2026-12-15
- **Deciders:** Christopher

## Decision
- Python (default 3.13, pinned in `.python-version` and `pyproject.toml`; also the Dockerfile). 3.13 is the newest release that Django 5.2 officially supports and that reviewers are likely to have installed; the project was first pinned to 3.15, which Django 5.2 does not list.
- Django + Django REST Framework (required by the brief); Django ORM and migrations
- pytest; ruff; mypy (strict on services and clients); import-linter (light contract, see ADR-0001)
- Poetry with `poetry.lock`
- PostgreSQL 16, shared by both APIs
- Docker / docker-compose for local dev, one service per deployable: `access-api`, `pokedex-api`, plus `postgres`. No Redis, RabbitMQ or MinIO.
- No CI pipeline (time-boxed test, dropped on 2026-12-15 after the first draft). `task check` runs lint -> types -> architecture tests -> tests -> `makemigrations --check` -> `pip-audit` locally.
- Config: environment variables, `.env.example` committed

## Decisions specific to this project
- **Token authentication:** DRF built-in `rest_framework.authtoken`, installed only in the `access` settings. `POST /api/login/` is a thin view over `ObtainAuthToken`. Tokens do not expire and there is one per user (to state in the README).
- **Login throttling:** `ObtainAuthToken` disables throttling by default, so a DRF throttle (`AnonRateThrottle` subclass, scope `login`, per client IP, 10/min via `DEFAULT_THROTTLE_RATES`) is attached to the login view only, with `as_view(throttle_classes=...)`. Counters live in `LocMemCache`, so they are per process: with several gunicorn workers the effective limit is multiplied and counters reset on restart (to state in the README). Tests clear the cache between tests.
- **PokeAPI client lifecycle:** `clients/pokeapi.py` mirrors the remote API and returns the parts of each response that we use, named as PokeAPI names them, as frozen dataclasses, tuples and frozensets (no dicts leave the client); a type is always its name, a `str`. It opens one `httpx.Client` per call, in a `with` block, so no connection outlives a call; within a call (for example the pages of one list) the connection is reused. Real HTTP calls are rare because responses are cached. It is built from settings (base URL, timeout, TTL) by a service-level builder in `config/container.py` (`build_group_service()`), which `urls_access.py` calls and passes to the view with `as_view(service=...)`. If a request later needs many calls, a per-request shared client is the next step.
- **User creation:** the brief defines exactly four access routes and no sign-up, so there is no register route. Users are created in the Django admin, enabled in the `access` settings only (`/admin/`); the first superuser comes from Django's `createsuperuser`. The admin needs sessions, CSRF and messages middleware; the token API ignores them. The README says so.
- **Static files:** admin assets are served by `whitenoise` (new runtime dependency, approved) because `DEBUG` is off (ADR-0004). `collectstatic` runs at container start; `STATIC_ROOT` is overridable so a container can write outside the bind mount.
- **Pokemon types:** `access` validates `<type>` against PokeAPI `/type` at runtime, accepting whatever PokeAPI returns (including `unknown` and `shadow`).
- **Pokemon list:** `pokedex` fetches the Pokemon of each of the user's types from `/type/<name>`, deduplicates with a set on the id (parsed from the Pokemon URL), sorts by id, and returns only `id` and `name`.
- **Cache:** Django `LocMemCache` (per process, no extra service), used only inside the PokeAPI client. One TTL setting (`POKEAPI_TTL`, 24h by default) covers types, Pokemon details and per-type lists; PokeAPI's data is static, so separate lifetimes add nothing. Memcached and the database cache were considered and not retained; a shared cache later needs an ADR.
- **PokeAPI unavailable** (and nothing cached): respond 503, no stale data.
- **Access API unavailable** (from `pokedex`): respond 503, never 401.
- **HTTP client library:** `httpx` (approved by Christopher; added to `pyproject.toml` at setup, not before).

## Consequences
- Tooling versions pinned; deviations require a new ADR.
- Each process has its own cache, so the first requests after a start call PokeAPI.
