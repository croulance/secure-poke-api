# SecurePokeAPI

Two Django REST APIs over the public [PokeAPI](https://pokeapi.co):

- an **access API** that handles login, tokens and Pokemon-type groups;
- a **pokemon API** that only returns the Pokemon whose type is among the caller's groups.

## How it fits together

```
client --token--> pokedex-api --(who is this, which groups?)--> access-api --> PostgreSQL
                       |
                       +--(types, pokemon)--> pokeapi.co
```

- **access-api** owns users, tokens and groups. It validates group names against PokeAPI's types.
- **pokedex-api** is stateless and has no database. For every request it asks the access API who the token belongs to, then filters PokeAPI data by that user's groups.
- One codebase and one Django project, two containers. Layers: `views -> services -> clients`, enforced by import-linter (`task arch`). `pokedex` never imports `access`: the only link between them is HTTP.

## Build and run

**You need** Docker with Compose v2 (`docker compose version` should work) and free ports `5432`, `8001` and `8002`. [go-task](https://taskfile.dev) is optional: every `task` shortcut below has a plain `docker compose` equivalent.

**1. Get the code and create your `.env`**

```bash
git clone https://github.com/croulance/secure-poke-api.git && cd secure-poke-api
cp .env.example .env
sed -i "s/^HOST_UID=.*/HOST_UID=$(id -u)/; s/^HOST_GID=.*/HOST_GID=$(id -g)/" .env   # Linux; skip on macOS and Windows
```

**2. Build the images and start the stack** (a few minutes the first time)

```bash
task docker:up:all
# or, without go-task:
docker compose up -d --wait postgres
docker compose --profile app up -d --build access-api pokedex-api
```

**3. Create the tables and a user**

```bash
docker compose exec access-api python manage.py migrate
docker compose exec -e DJANGO_SUPERUSER_PASSWORD=change-me access-api \
    python manage.py createsuperuser --noinput --username admin --email admin@example.com
```

That gives you the user `admin` with the password `change-me`, for local use only. There is no sign-up route: users are created in the Django admin of the access API (<http://localhost:8001/admin/>, under *Authentication > Users*), or in bulk with the seed command below. A user's groups are edited on the same page, and unticking *Active* cuts their access immediately.

**4. Check that both APIs are up**

```bash
curl localhost:8001/healthz     # {"status": "ok"}   access API
curl localhost:8002/healthz     # {"status": "ok"}   pokemon API
```

**5. Try it** (the next section is a copy-paste walk-through)

To stop everything and keep the data: `task docker:down` (or `docker compose --profile app down`). To also delete the database: `task docker:reset`.

## Try it

```bash
# log in: returns {"token": "..."}
curl -s -X POST localhost:8001/api/login/ -H 'Content-Type: application/json' \
     -d '{"username": "admin", "password": "change-me"}'

TOKEN=<the token above>

# join two groups (the type name is case-insensitive)
curl -s -X POST localhost:8001/api/group/Fire/add/   -H "Authorization: Token $TOKEN"
curl -s -X POST localhost:8001/api/group/flying/add/ -H "Authorization: Token $TOKEN"
# {"id": 1, "username": "admin", "email": "admin@example.com", "groups": ["fire", "flying"]}

# the pokemon API, same token
curl -s localhost:8002/api/pokemon/           -H "Authorization: Token $TOKEN"   # [{"id": 4, "name": "charmander"}, ...]
curl -s localhost:8002/api/pokemon/charizard/ -H "Authorization: Token $TOKEN"
# {"id": 6, "name": "charizard", "height": 17, "weight": 905, "types": ["fire", "flying"]}

# a Pokemon outside your groups answers exactly like one that does not exist
curl -s localhost:8002/api/pokemon/bulbasaur/ -H "Authorization: Token $TOKEN"   # {"detail": "Not found."}
```

## Seed realistic data

To test with many users, fill the access database with demo users and groups:

```bash
docker compose exec access-api python manage.py seed_demo_data --password change-me
```

It creates three **scenario users** that go back to the same groups on every run, and **50 numbered users** (`demo-user-001`, `demo-user-002`, ...) who each hold a random but repeatable set of up to 5 groups, some of them none:

| User | Groups |
|---|---|
| `demo-no-groups` | none |
| `demo-fire-flying` | `fire`, `flying` |
| `demo-all-types` | every type |
| `demo-user-NNN` | random, up to `--max-groups` |

- **Options:** `--users N` (default 50), `--max-groups K` (default 5), `--seed S` (default 1). 200 users take a few seconds.
- **The password is required** and applies to every demo user. There is no default, so nothing weak is ever created by accident. `change-me` is only this README's example: use the command on a local database only.
- **Same rules as the API.** Groups are added through the same service, so a name must be a type PokeAPI lists. It needs PokeAPI once, and stops before creating anything if PokeAPI is down.
- **Safe to run again.** Existing users keep their password and nothing is duplicated. The three scenario users are reset to their groups each time, so a manual test always starts from the same state. Numbered users are only ever added to, and raising `--users` adds users without changing the earlier ones.
- **All or nothing.** If PokeAPI fails at any point, the command stops and keeps nothing.

Then try both APIs with [`docs/http/secure-poke-api.http`](docs/http/secure-poke-api.http), made for the HTTP Client of PyCharm and IntelliJ (VS Code's REST Client does not support its token handlers: use the curl commands under "Try it" there). Run its requests from top to bottom: each says which status it expects, and the scenario users make the answers predictable.

## Run the tests

You do not need Python on your machine: the tests run in the `python` service of the compose file, which has every dev tool. They use an in-memory SQLite database and `respx` stands in for PokeAPI and the access API, so they need no network and no running API.

```bash
docker compose run --rm --no-deps python pytest
```

It ends with a line like `... passed in 2s`. To run every check (lint, format, types, architecture, tests) in one go:

```bash
docker compose run --rm --no-deps python sh -c \
  "ruff check . && ruff format --check . && mypy src clients common config tests && lint-imports && pytest -q"
```

With Poetry 2.2+ and Python 3.13 on your machine instead, `task setup` installs the dependencies, then `task test` runs the tests and `task check` runs everything, including the migration check and the dependency audit.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `port is already allocated` | Something else uses `5432`, `8001` or `8002` (often a local PostgreSQL). Stop it, or change the published port in `docker-compose.yml`. |
| `env file ... .env not found` | Step 1 was skipped: `cp .env.example .env`. |
| `Permission denied` on `.pytest_cache` or `.mypy_cache` | `HOST_UID` in `.env` is not your user id: run the `sed` line from step 1 again. |
| The pokemon API answers `503` | It cannot reach the access API or PokeAPI. Check `docker compose --profile app logs access-api` and your internet connection. |
| The pokemon API answers `401` | The token is wrong, or the user is deactivated. Log in again. |
| `POST /api/group/<type>/add/` answers `404` | The name is not a PokeAPI type. The list is at <https://pokeapi.co/api/v2/type>. |
| `orphan containers` warning | Harmless. `docker compose --profile app down --remove-orphans` clears it. |

## Routes

| API | Route | Purpose | Answers |
|---|---|---|---|
| access | `POST /api/login/` | Log in, returns `{"token": ...}` | 200, 400 (bad credentials or missing field), 429 |
| access | `POST /api/group/<type>/add/` | Add the current user to a type group | 200, 401, 404 (not a PokeAPI type), 503 |
| access | `POST /api/group/<type>/remove/` | Remove the current user from a type group | 200, 401 |
| access | `GET /api/user/me/` | Current user and groups | 200, 401 |
| pokedex | `GET /api/pokemon/` | Visible Pokemon, `id` and `name` only, sorted by id | 200, 401, 503 |
| pokedex | `GET /api/pokemon/<id or name>/` | Details of a visible Pokemon | 200, 401, 404, 503 |

Every route ends with a `/`. Without it Django answers `301` to the same URL with the slash, and many clients resend a redirected POST as a GET. `add` and `remove` return the updated user, in the same shape as `/api/user/me/`. Authenticated routes expect `Authorization: Token <key>`. Errors use DRF's standard body, `{"detail": "..."}`, and never name an upstream system.

## Interpretation of the brief

The brief is short, so these are the points it left open and how we read them:

| The brief says | Our reading |
|---|---|
| `POST /api/login/` "logs the user in and returns a token" | DRF token authentication: `{"token": "..."}`, then `Authorization: Token <key>`. A wrong password, an unknown user and an inactive user all get the same `400`. The brief has no sign-up route, so users are created in the Django admin. |
| `add`: "the available types must match the Pokemon types in the PokeAPI" | The name is checked against PokeAPI's `/type` at request time, so the list never goes stale. It includes `unknown`, `shadow` and `stellar`, and it is case-insensitive. An unknown type is a `404`. |
| What `add` and `remove` answer | The updated user, in the same shape as `/api/user/me/`, so a client sees the result without a second call. Both are idempotent. |
| `remove` | Not checked against PokeAPI: a user can always leave a group, even when PokeAPI is down. |
| `GET /api/user/me/`: "the current user and groups he belongs to" | `id`, `username`, `email` and `groups` (type names, sorted). |
| "some pokemons have multiple types, you must handle this case properly" | A Pokemon is visible if **at least one** of its types is one of the user's groups: Charizard (fire and flying) shows for a user in `fire` only. It is listed once. |
| `GET /api/pokemon/`: "(only id and name ???)" | `id` and `name` only, sorted by id, as a plain list. No pagination, which would change the shape the brief asks for. |
| `GET /api/pokemon/<id or name>/`: "the requested Pokemon details" | `id`, `name`, `height`, `weight` and `types`, not PokeAPI's whole payload. An id or a name, in any letter case. |
| "the user must only be able to access pokemons with a matching type" | A hidden Pokemon is a `404` identical to a missing one, not a `403`, so the API reveals nothing about which Pokemon exist. |
| "a separate API that will consume it" | `pokedex` is its own deployable, with no database. On every request it asks the access API who the caller is, with the caller's own token. If the access API is down it answers `503`, never `401`. |

The reasons are in "Rules worth knowing" below and in [`docs/adr/`](docs/adr/).

## Rules worth knowing

- **Visibility.** A Pokemon is visible if **at least one** of its types is one of the user's groups. A Pokemon with several types is listed once.
- **A 404 on a Pokemon means "does not exist or not in your groups".** A name that cannot exist (anything but letters, digits and hyphens, or longer than 64 characters) gets the same 404, and PokeAPI is not called. A hidden Pokemon and a missing one give the identical response, so the API reveals nothing about data a user cannot access.
- **Groups.** A group is a PokeAPI type (`fire`, `flying`, ...), including `unknown`, `shadow` and `stellar`, which currently list no Pokemon. Names are normalized (trimmed, lowercase). Adding a group twice, or removing one you don't have, is not an error. Removing never calls PokeAPI, so it works even when PokeAPI is down.
- **Upstream failures are a 503**, with the generic body `{"detail": "Service temporarily unavailable."}`. If the access API is down, `pokedex` answers 503, never 401, so a valid token is not refused because of an outage. A group whose type PokeAPI no longer knows is skipped in the list.
- **Authentication is not cached.** `pokedex` asks the access API about the token on every request, so a deactivated user loses access on their next request.
- **PokeAPI responses are cached** in memory for `POKEAPI_TTL` seconds (24 hours by default), per process. Failures and 404s are never cached.
- **Login is throttled** to 10 requests a minute per client address. The counters live in each process's memory: with several workers the effective limit is multiplied, and a restart resets it.

## Configuration

Everything comes from environment variables; `.env.example` shows the shape and `.env` is never committed.

| Variable | Used by | Meaning |
|---|---|---|
| `DJANGO_SECRET_KEY` | both | Django secret key. Use a long random value outside local use |
| `DJANGO_DEBUG` | both | `false` by default |
| `DJANGO_ALLOWED_HOSTS` | both | Comma-separated host names |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` | access | Database connection |
| `ACCESS_API_URL`, `ACCESS_API_TIMEOUT` | pokedex | Where the access API is, and how long to wait for it (seconds) |
| `POKEAPI_BASE_URL`, `POKEAPI_TIMEOUT`, `POKEAPI_TTL` | both | PokeAPI address, timeout and cache lifetime (seconds) |

## Layout and layers

`views -> services -> clients`, enforced by import-linter (`task arch`, or `lint-imports` in the container).

```
clients/        HTTP clients (PokeAPI, access API); import nothing from the apps
common/         rules shared by both APIs: name normalization, shared errors
config/         settings per API, URL roots, and container.py (dependency wiring)
src/access/     access API: models, services, views, admin, and the seed_demo_data command
src/pokedex/    pokemon API: authentication, services, views
tests/          one folder per package
docs/           decisions (ADRs), glossary, ready-to-run HTTP requests for both APIs
```

`task --list` shows every shortcut; `task fmt` formats the code and fixes lint.

## Security notes and known limits

- **Tokens** are DRF tokens: stored as-is in the database, one per user, with no expiry and no logout.
- **TLS.** The APIs speak plain HTTP and tokens travel in headers. In production they belong behind a reverse proxy that terminates TLS. Behind a proxy, DRF's `NUM_PROXIES` must be set, or the login throttle sees only the proxy's address.
- **`/admin/`** is served by the access API and has no brute-force protection. Restrict it at the proxy or by network.
- **`docker-compose.yml` is for local development:** it runs Django's development server, mounts the source and uses a default database password. Its ports (`5432`, `8001`, `8002`) are published on `127.0.0.1` only, so nothing is reachable from other machines.

## Not implemented yet

- Structured JSON logs and a request id carried across both APIs (the design is in ADR-0004).
- Out of scope on purpose: token expiry or logout, roles beyond type groups, a shared cache, persisting Pokemon data, CI.

## More

The decisions and their reasons are in [`docs/adr/`](docs/adr/), the vocabulary in [`docs/glossary.md`](docs/glossary.md), and ready-to-run requests in [`docs/http/`](docs/http/): [`secure-poke-api.http`](docs/http/secure-poke-api.http) for both APIs and [`pokeapi.http`](docs/http/pokeapi.http) for PokeAPI itself.
