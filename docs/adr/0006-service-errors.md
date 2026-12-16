# 0006. Service errors are domain exceptions

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** Christopher
- **Amends:** ADR-0004 (where an error becomes an HTTP answer). The answers themselves do not change.

## Context
CLAUDE.md said "services raise DRF exceptions". That ties the layer that carries the rules to the web framework: a service cannot be read, tested or reused without `rest_framework`, and the HTTP status of a rule leaks into it.

## Options considered
1. **Services raise DRF exceptions** (`NotFound`, an `APIException` subclass): no translation code, but services depend on DRF.
2. **Services raise plain domain exceptions, each view translates:** one `try/except` per route, repeated in every app.
3. **Services raise plain domain exceptions, the base view translates in `handle_exception`:** one small mapping per app; no global handler.
4. **A global `EXCEPTION_HANDLER`:** rejected in ADR-0004.

## Decision
Option 3.

- Services import nothing from DRF. They raise explicit classes: `UnknownType` (in `access.services`) and `UpstreamUnavailable` (in `common.exceptions`, shared by both services). A client failure (`PokeApiUnavailable`) is caught in the service and re-raised as `UpstreamUnavailable`, because views never import clients.
- The base view of each app overrides `APIView.handle_exception` and maps domain errors to DRF's: `UnknownType` to `NotFound()` and `UpstreamUnavailable` to `ServiceUnavailable` (`common.http`, a 503 with the generic detail). Everything else goes to DRF's default handling.
- URL-level tests pin the HTTP answers; service tests pin which domain exception a rule raises.

## Consequences
- Positive: services are framework-free; the status code of an error lives in the view layer; ADR-0004's response contract is unchanged.
- Negative / trade-offs: one mapping to keep per app, and a new domain exception means a line in it.
