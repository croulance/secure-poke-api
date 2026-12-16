# SecurePokeAPI

Two Django REST APIs over the public [PokeAPI](https://pokeapi.co): an **access API** that handles login, tokens and Pokemon-type groups, and a **pokemon API** that only returns the Pokemon whose type is in the user's groups.

> **Status:** work in progress. The design is decided (see `docs/adr/`); the routes below are not implemented yet.

## How it fits together

```
client --token--> pokedex-api --(who is this, which groups?)--> access-api --> PostgreSQL
                       |
                       +--(types, pokemon)--> pokeapi.co
```

- **access-api** owns users, tokens and groups. It validates group names against PokeAPI's types.
- **pokedex-api** is stateless. It authenticates a request by asking the access API, then filters PokeAPI data by the user's groups.
- One codebase and one Django project, two containers. Layers: `views -> services -> clients`.

## Routes

| API | Route | Purpose |
|---|---|---|
| access | `POST /api/login/` | Log in, returns a token |
| access | `POST /api/group/<type>/add/` | Add the current user to a type group |
| access | `POST /api/group/<type>/remove/` | Remove the current user from a type group |
| access | `GET /api/user/me/` | Current user and groups |
| pokedex | `GET /api/pokemon/` | Visible Pokemon (`id`, `name`) |
| pokedex | `GET /api/pokemon/<id or name>/` | Details of a visible Pokemon |

## Run

```bash
cp .env.example .env
task docker:up:all        # PostgreSQL, access-api on :8001, pokedex-api on :8002
task check                # lint, types, architecture, tests, migrations, audit
```

**Creating users.** The brief defines no sign-up route, so users are created in the Django admin of the access API:

```bash
docker compose exec access-api python manage.py migrate
docker compose exec access-api python manage.py createsuperuser
# then open http://localhost:8001/admin/ , log in, and add users under Authentication > Users
```

`task` is [go-task](https://taskfile.dev); `task --list` shows every command. Running `task check` on the host needs Poetry 2.2+ and Python 3.15 (`task setup` installs the dependencies).

## Design notes

- A Pokemon the user may not see returns the same **404** as one that does not exist, so the API reveals nothing about data a user cannot access. A 404 therefore means "does not exist or not in your groups".
- Error responses carry a stable `code` and never expose internals; the real reason is in the server logs, linked by the `X-Request-ID` header.
- PokeAPI responses are cached in memory with configurable TTLs (24h by default).
- Tokens are DRF tokens: they do not expire and there is one per user.

The decisions and their reasons are in [`docs/adr/`](docs/adr/), the vocabulary in [`docs/glossary.md`](docs/glossary.md), and ready-to-run PokeAPI requests in [`docs/http/pokeapi.http`](docs/http/pokeapi.http).
