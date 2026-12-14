## What changed

<!-- Describe the problem solved, observable behavior changes, and main affected paths. -->

- Affected components:<!-- Sources/adapters, topics/catalog, radar/events, workflows/settings, production/content studio, slides/narration/plugins, API/contracts, documentation/CI -->
- Main paths:

## Contracts and safety

- [ ] For cross-module field or schema changes, update `docs/implementation-contract.md`, frontend types, or Alembic migrations as appropriate.
- [ ] Preserve the single topic configuration entry point (`get_pipeline_config().topic`), SSRF protection, budget limits, factual citations, and optimistic version checks.
- [ ] Do not commit `.env`, `admin-password`, `instance.json`, `storage/`, database files, or real credentials.

## Tests and verification

<!-- List commands actually run and their results. Explain checks not run, such as when PostgreSQL, LibreOffice, or model credentials are unavailable. -->

```text
Command:
Result:
```
