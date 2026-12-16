# 0004. Error responses and logging

- **Status:** accepted. Built so far: the client-side error contract, and plain-text log lines at the critical points (an upstream that cannot answer, an unexpected crash). Still to do: JSON output and the request id.
- **Date:** 2026-12-15
- **Deciders:** Christopher
- **Revision (2026-12-15):** the first draft defined a custom `{"code", "message"}` error contract and a custom exception handler. It was dropped the same day, before any code depended on it: the brief specifies no error format, and DRF's defaults already keep the properties we care about (see below).

## Context
Both APIs return errors to clients and run in separate containers. API error responses must reveal nothing about the software internals or about data the user may not access (see the 404 rule in ADR-0002), yet operators need logs that say what happened. Errors have two audiences.

## Options considered
1. **Return the real error to the client:** easy to debug, but leaks internals and permission information.
2. **Custom public error contract (`{"code", "message"}`) with a custom exception handler:** uniform shape, but code and tests the brief does not ask for.
3. **DRF's standard error responses, plus detailed operator logs linked by a request id:** safe for clients, diagnosable for operators, almost no code.

## Decision
Option 3. No custom exception handler.

**Client side**
- Errors use DRF's standard exceptions and bodies (`{"detail": ...}`, or field errors for validation). The properties below hold by default and are pinned by tests:
  - a failed login is a 400 that is identical for a wrong password, an unknown user and an inactive user;
  - a hidden Pokemon and a missing one give the identical 404 (ADR-0002);
  - an unexpected exception gives Django's generic 500 with no internals;
  - a throttled login is a 429 with a `Retry-After` header. DRF's default 429 body also mentions the wait time; this is accepted.
- An unavailable upstream (PokeAPI, or the access API seen from `pokedex`) answers 503 through a small `APIException` subclass with a generic detail ("Service temporarily unavailable."), never naming the dependency.
- Never in a response: tracebacks, SQL, paths, upstream URLs or messages, which dependency failed, or why access was refused.
- The request id is returned **only in the `X-Request-ID` response header**. A client-supplied id is accepted if well-formed, otherwise one is generated.
- `DEBUG=False` outside tests.

**Logging**
- Structured JSON to stdout, one record per event, fields: `timestamp`, `level`, `service` (`access` or `pokedex`), `request_id`, `event` (stable dotted name, e.g. `pokemon.access_denied`), plus context (`user_id`, `pokemon`, `reason`, `upstream`, `upstream_status`, `duration_ms`).
- Responses DRF handles are already logged by Django's `django.request` logger (4xx as warning, 5xx as error with traceback). Reasons only an operator should see (a hidden Pokemon with `reason=no_matching_type`, an upstream failure with its status and latency) are logged once, with the request id. Where that call lives (service or view) is decided in the logging step; the rule is one log line per incident.
- Levels: access refused (hidden Pokemon) is `info`; upstream unavailable or timeout is `warning` or `error` depending on impact; cache backend errors are `warning` and the request continues without cache.
- Never logged: tokens, passwords, the `Authorization` header. No PII beyond the user id.
- `pokedex` forwards `X-Request-ID` to the access API so one request can be followed across both containers.

## Consequences
- Positive: no custom error code to maintain; no information leaks through errors; incidents are traceable from a client-reported request id to the log.
- Negative / trade-offs: error bodies are DRF-shaped, not uniform across the APIs; debugging a 404 requires log access (the README states that 404 means "does not exist or not in your groups").
- Follow-ups: request-id middleware and JSON log formatting; tests assert that hidden and missing Pokemon give identical responses and that no secret appears in logs.
