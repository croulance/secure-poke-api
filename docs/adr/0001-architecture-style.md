# 0001. Architecture style: layered services (views, services, clients), two deployables

- **Status:** accepted
- **Date:** 2026-12-15
- **Deciders:** Christopher

## Context
SecurePokeAPI is a time-boxed technical test (Selfee backend, Django REST required). It needs two APIs over the public PokeAPI:
- an **access API** (`access`): login, token, Pokemon-type groups, current user;
- a **pokemon API** (`pokedex`): lists and details of the Pokemon the user may see, authenticated through the access API.

A strict hexagonal + DDD design would add ports, mappers and aggregates that this scope does not justify. We still want code that is readable, isolated and testable without network.

## Options considered
1. **Hexagonal + DDD:** strong boundaries and testability. Cons: many files and mapping code for two small APIs; overkill for the scope.
2. **Layered services with simple isolation:** `views -> services -> clients`. Pros: little ceremony, still testable with fake clients. Cons: fewer guarantees; discipline enforced by review and a light architecture test.
3. **Fat views / fat models:** fastest. Cons: logic tied to HTTP and ORM, hard to test.

## Decision
Option 2, deliberately **not** strict hexagonal/DDD.

- **One repository, one Django project, two deployables.** `access` and `pokedex` run separately, each in its own Docker container, with its own settings module and URL root. They share one PostgreSQL database.
- **Layers:** views (DRF) call services; services call clients and, in `access`, the ORM. Dependencies point one way only. Views never import clients directly; services never import views.
- **Dependency injection:** services and clients are built in `urls.py` (or a small `config/container.py` it imports) and passed to views with `as_view(service=...)`. Views declare the attribute on the class. Injected objects are stateless and thread-safe.
- **`access` is almost plain Django/DRF** (models, serializers, views). A service exists only where a rule needs one (add/remove group with type validation).
- **`pokedex` has no data of its own.** It authenticates with a standard DRF `BaseAuthentication` class whose `authenticate()` calls the access API (`GET /api/user/me/`) with the received token, and returns a small non-DB user (id, username, groups). `pokedex` never imports `access` and never reads its tables.
- **External HTTP clients** (`access` API, PokeAPI) live in `clients/` at the project root, depend on nothing in `access` or `pokedex`, and can be used by both.
- **Authentication:** DRF built-in `rest_framework.authtoken` (ADR-0003).
- **Errors:** pure DRF (ADR-0004). Services raise DRF exceptions, and DRF's default handler turns them into responses. PokeAPI or access API unavailable maps to 503 through a small `APIException` subclass.

## Consequences
- Positive: small, readable code; services and views testable with fake clients, no network.
- Negative / trade-offs: boundaries rely on a light import-linter contract and on review; no domain layer to protect business rules; the two APIs share a codebase and database even though they are deployed separately.
- Strict typing is applied to services and clients, the code that carries the rules, and lighter on views and models.
- Revisit if the project grows real domain rules.
