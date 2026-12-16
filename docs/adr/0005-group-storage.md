# 0005. Group storage

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** Christopher

## Context
A user belongs to type groups (fire, flying, ...). `GET /api/user/me/` exposes them and `pokedex` uses them to decide which Pokemon a user may see, so a wrong or duplicated group is a visibility bug. The first sketch used Django's `auth.Group`. It is a global row with permissions attached, nothing ties its names to PokeAPI types, and the brief calls them "groups" (`/api/group/<type>/...`): a group here is nothing more than a type a user belongs to, not a standalone entity.

## Options considered
1. **`django.contrib.auth.Group` and `user.groups`:** no model and no migration, but rows outlive their members, names are free text with no normalization, the permission machinery is unused, and the admin would show two unrelated "Groups".
2. **A dedicated `TypeGroup(user, type_name)` model:** one row per group a user belongs to, rules enforced by the database, a migration and an admin inline to write.

## Decision
Option 2, in `access` only.

- One word from the routes to the table: `group` in the API, `TypeGroup` in the model.
- `TypeGroup` has a foreign key to the user (`CASCADE`) and a `type_name` (max 64 characters).
- **Unique** on `(user, type_name)`: adding twice, or two racing requests, cannot create a duplicate. The service uses `get_or_create`, which the constraint makes race-safe: a lost race is retried as a lookup.
- **Check constraint:** `type_name` is non-empty, lowercase and without surrounding spaces. The database refuses anything `normalize_name` would have changed, whatever the entry point (service, admin, shell).
- The service normalizes and validates a name against PokeAPI `/type` on `add` only. `remove` never calls PokeAPI, so a user can always drop a group, even a type PokeAPI no longer lists, and even when PokeAPI is down.
- The admin shows the groups as an inline on the user page, and `auth.Group` is unregistered there. Only the check constraint guards admin input: a made-up lowercase name such as `banana` is accepted there, and `pokedex` ignores a type PokeAPI does not know.
- `pokedex` never reads this table. It gets the groups from `GET /api/user/me/`.

## Consequences
- Positive: duplicates and malformed names are impossible at the database level; no orphan rows; the code names match the glossary.
- Negative / trade-offs: one model, one migration and one admin inline to maintain instead of Django's built-in groups.
- Follow-ups: an optional `prune_unknown_types` command (dry run by default) if stale rows ever show up. No scheduler.
