# Nodeglass architecture rules

These rules apply to all repository changes.

- Keep `backend/app/main.py` as the application composition root. Do not add routes, SQL queries, business rules, worker state, or analysis algorithms there.
- Add HTTP resources under `backend/app/api/routes/`. Route handlers validate inputs, inject resources, invoke services, and format responses only.
- Never call one route handler from another. Put shared behavior in an application service.
- Put meaningful persistence queries in `backend/app/repositories/`; preserve service-level transaction ownership and SQLite snapshot boundaries.
- Keep parsing, extraction, resolution, scanning, graph, and flow algorithms independent of FastAPI and HTTP exceptions.
- Do not share SQLAlchemy sessions across threads. Preserve the single scan worker, cooperative cancellation, atomic scan publication, graph admission lock, and deterministic shutdown.
- Preserve launch-token authentication, constant-time comparison, strict origin validation, localhost binding, source containment/hash checks, and Electron renderer isolation.
- Keep `frontend/src/App.tsx` as composition only. Pages belong in `pages/`; cohesive product behavior belongs in `features/`; shared components and API infrastructure must not import feature implementations.
- React Query owns server state, the workspace store owns cross-feature navigation/selection state, and ephemeral presentation state remains local.
- Preserve scan-generation cache keys, request cancellation, stale-entity recovery, and selection invalidation.
- Do not create generic `utils`, `helpers`, or `common` modules. Name modules for one cohesive responsibility.
- Add tests for contract, security, concurrency, or analysis behavior changed by a patch. Run backend tests, frontend type checking, and the production build before completion.

