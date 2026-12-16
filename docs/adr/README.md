# Architecture Decision Records

Format: MADR-style, one file per decision, numbered `NNNN-kebab-title.md`, never renumbered.

**Lifecycle:** `proposed` → `accepted` → (`deprecated` | `superseded by NNNN`). Accepted ADRs are immutable except for status; to change a decision, write a new ADR that supersedes it.

**When to write one:** a choice that is costly to reverse, affects several modules, or that a newcomer would ask "why?" about.

**Gates:** ADR-0001, 0002, 0003 must be `accepted` before any production code is written (see CLAUDE.md §1).

## Index

| # | Title | Status |
|---|---|---|
| 0001 | Architecture style | accepted |
| 0002 | Naming and layout | accepted |
| 0003 | Stack and tooling | accepted |
| 0004 | Error responses and logging | accepted |
| 0005 | Group storage | accepted |
| 0006 | Service errors are domain exceptions | accepted |
