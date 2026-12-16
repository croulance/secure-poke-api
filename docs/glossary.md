# Glossary (ubiquitous language)

| Term | Definition | Context |
|---|---|---|
| Access API | The API that owns users, tokens and groups (`access`). | access |
| Pokemon API | The API that lists and details visible Pokemon (`pokedex`), authenticating through the access API. | pokedex |
| Type | A Pokemon type as defined by PokeAPI `/type` (fire, flying, ...). | both |
| Group | A Pokemon-type group a user belongs to, named after the type (the brief's word: `/api/group/<type>/...`). A user may belong to several. Stored as `TypeGroup` (ADR-0005). | access |
| Token | DRF `authtoken` key sent as `Authorization: Token <key>`. No expiry. | access |
| Current user | The authenticated user and the groups they belong to, as returned by `GET /api/user/me/`. | both |
| Visible Pokemon | A Pokemon with at least one type that is in the user's groups. | pokedex |
| Hidden Pokemon | A Pokemon the user may not see. Indistinguishable from a non-existent one (404). | pokedex |
| Request id | Correlation id planned for the `X-Request-ID` header and the log records (ADR-0004). Not built yet. | both |
