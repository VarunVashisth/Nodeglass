# Nodeglass architecture

Nodeglass is a local modular monolith: Electron owns the desktop lifecycle, a React renderer presents analysis, and an authenticated localhost FastAPI process owns persistence and static analysis. Source repositories are read but never imported or executed.

## Backend structure

- `app/main.py` composes the application and owns no feature logic.
- `app/core/` contains validated settings, application resources, lifecycle, exceptions, and error mapping.
- `app/api/router.py` registers resource routers from `api/routes/`.
- `app/middleware/` enforces launch authentication and renderer origin policy.
- `app/services/` contains application orchestration and the independently reusable analysis algorithms. HTTP modules never enter the analysis pipeline.
- `app/repositories/` contains meaningful project, source-file, and entity queries.
- `app/db/` owns SQLAlchemy engine/session creation and the persisted model.
- `app/workers/` owns scan admission, job state, cancellation, and executor shutdown.
- `app/schemas/` contains resource-specific public contracts.

Dependency direction is `routes -> services -> repositories / analysis / workers`, with repositories depending only on database models and sessions. Lower layers do not import routes or the FastAPI application.

## Analysis lifecycle and transactions

Opening a project records its canonical root. A scan discovers eligible files, validates size and ignore rules, parses supported languages with Tree-sitter, extracts normalized entities, resolves relationships, and atomically replaces the changed snapshot. A failure or cancellation rolls the transaction back, leaving the previous committed analysis visible. Sessions are request- or worker-scoped and never cross threads.

`ScanManager` admits one scan across all open projects. Job transitions are protected by a lock, cancellation is cooperative, and shutdown signals cancellation before joining the executor outside the event loop. Graph generation has an independent non-blocking admission lock; concurrent expensive requests receive 429.

Graph and symbol-detail services explicitly begin SQLite read transactions so their related file/entity queries observe one committed WAL snapshot. The database schema and indexes remain backward-compatible; this refactor introduces no migration.

## Frontend structure and state

`App.tsx` composes `RepositoryExplorerPage`. Application providers live under `app/`, complete screens under `pages/`, graph and inspector behavior under `features/`, reusable presentation under `components/`, the authenticated client under `lib/api/`, and workspace navigation under `store/`.

React Query owns backend snapshots. Query keys include the scan generation ID, in-flight snapshot requests are cancelled before a rescan, 404 detail responses invalidate stale selections, and AbortSignals propagate to fetch. Zustand owns repository, view, focus, selection, file, traversal direction, and depth. Component-only controls remain local.

## Electron and security boundaries

Electron creates a random launch token, passes it only through the backend child environment and authenticated requests, validates the one-line backend handshake, and redacts the token from child diagnostics. The server binds to loopback. Middleware uses constant-time bearer comparison and rejects unexpected origins.

The renderer has context isolation, Node integration disabled, sandboxing enabled, denied new windows/webviews, and restricted navigation. The preload exposes only backend connection metadata and native folder selection. Source previews require path containment, the scan-time content hash, valid UTF-8, and the size limit.

## Extension procedures

To add an API resource, create a cohesive router in `api/routes/`, put orchestration in a named service, add repository queries only when they express a meaningful persistence operation, register the router centrally, and add contract/security tests.

To add a frontend page, create it under `pages/`, compose feature modules, add server-state hooks/query keys near the relevant API feature, and keep `App.tsx` limited to composition. Do not add routing until multiple navigable pages exist.

To add a language, register its extension and Tree-sitter language in the parser boundary, implement language-specific extraction while emitting the normalized entity contract, extend resolution only where semantics require it, and add extraction, resolution, graph, flow, and crash-regression fixtures. Unrelated API and UI modules must not change.

