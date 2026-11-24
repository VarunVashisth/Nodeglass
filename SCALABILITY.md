# Backend scalability audit

Audit date: 25 November 2026. Baseline: commit `de4b235`.

The application can complete the tested 50,000-file synthetic workload using its existing local architecture. It does not yet provide consistently low API latency for large changed repositories. The main remaining costs are loading every entity for resolution, SQLAlchemy change tracking and commit, and constructing complete call graphs before truncation. File count alone is insufficient to predict resource requirements.

## Changes

- Keep one analysis thread and reject overlapping scans with HTTP 409. There is no admitted backlog of repository jobs. Each request and scan owns its SQLAlchemy session; sessions never cross worker boundaries.
- Add cooperative cancellation through `POST /api/projects/{id}/cancel`, with checkpoints during discovery, between files, during resolution, and before the changed-scan commit. Cancellation closes the worker session and rolls back the whole scan. Shutdown signals cancellation, joins the worker outside the event loop, cancels pending work, and disposes database connections.
- Add discovery, parsing, resolution, and commit phases and stage timing counters. Submission failures become terminal errors instead of leaving a permanently running job. A failed scan can be retried. Each worker captures its own job record so late cleanup failures cannot overwrite a newer scan generation.
- Query stale analysis versions as distinct file IDs in SQLite instead of hydrating function entities and their JSON into Python just to check versions.
- Skip entity hydration and resolution when all content hashes and analysis versions are unchanged. Files are still read and hashed, so preserving timestamps cannot conceal changed content.
- Replace the per-call repository-wide arrow/function search with the existing lexical symbol table. Candidate selection and resolution rules remain unchanged.
- Preserve nulls during entity bulk insertion, allowing better batching without reordering scope parents and children.
- Add the missing index on `entities.target_file_id`, including initialization of existing databases. SQLite foreign-key cascades and SET NULL actions otherwise risk scanning unrelated entities. Retain existing file, repository, scope, target, and unique repository/path indexes. Set a 30-second SQLite busy timeout; retain WAL and foreign-key enforcement.
- Query imports only for dependency graphs. An unfocused dependency overview loads at most `limit + 1` files, preserving truncation and edge filtering. Focused dependency traversal still considers the repository. Flow queries load the selected file and referenced targets, retaining cross-file call metadata. Symbol details load local entities, incoming relationships, and the required scope ancestors.
- Explicitly begin SQLite read transactions for graph and symbol-detail responses. File and entity reads share a committed snapshot even when a scan commits concurrently.
- Admit one graph construction at a time; concurrent graph requests receive HTTP 429 immediately. This prevents multiple full call-graph allocations and avoids filling the request thread pool with waiting graph tasks.
- Encode the potentially large `/files` JSON response inside its synchronous request thread rather than leaving JSON encoding to the event loop.
- Add frontend cancellation and phase reporting. Render file rows in pages of 200 with a path filter rather than mounting tens of thousands of rows.

## Concurrency and reliability assessment

Parsing, extraction, symbol resolution, and graph generation do not execute directly on FastAPI's async event loop: scans use a dedicated thread, and synchronous routes use FastAPI's request threads. Python extraction, resolution, ORM work, and graph building remain predominantly CPU-bound and contend for the GIL. An idle event loop therefore does not guarantee short request latency. Large response serialization can also use CPU on the event loop; the unbounded file-list response now explicitly encodes in its request thread. Additional parsing threads would not necessarily improve throughput, and extra concurrent writers would increase SQLite contention.

The single scan transaction intentionally preserves the last successful analysis on failure, cancellation, or process interruption. Readers can continue using the committed WAL snapshot. Entity inserts are batched per file; file flushes and resolution updates remain numerous. Project creation is another writer and can wait or fail under the SQLite busy timeout during a long scan. The timeout is not a transaction retry mechanism.

Admission and cancellation state are local to one application process. The supplied launcher runs one Uvicorn process. Multiple server processes sharing the database are unsupported: their job locks and cancellation state would be independent. Job status is in memory, so a restart reports idle rather than restoring historical status or resuming interrupted work. SQLite rolls back unfinished writes, and the user can rescan.

Cancellation is cooperative. It cannot interrupt an individual Tree-sitter parse, extraction call, entity-loading query, blocking filesystem operation, or SQLite commit. Shutdown has the same limitation. Files have a 2 MiB input limit, but a single complex file can still create many entities or expensive control-flow structures.

## Benchmark method

Run `.venv/bin/python -m scripts.benchmark_analysis --files 1000`, substituting 10000 or 50000. The fixture uses Python modules in directories of 100 files, imports, two functions, lexical parameters, a variable-bound callable, and a call. Source is never executed. Each fresh process performs a cold scan, an unchanged scan, and a scan after appending one comment to one file. The baseline uses the same harness against the original source exported from Git. Workload analysis runs are sequential.

These are small synthetic files, not production repositories with thousands of lines per file. They exercise the former per-call quadratic search and cross-file module resolution. Results must not be extrapolated to an arbitrary repository of the same file count. JavaScript/TypeScript, scopes, hooks, flow paths, and graph semantics are covered by regression tests rather than this throughput fixture.

The harness polls an authenticated health request followed by a status request every approximately 50 ms during analysis. Latency is the combined pair, measured through FastAPI TestClient in the analysis process. It includes server scheduling and serialization but excludes network and Electron rendering. Polling contributes to CPU and SQL counts. Analysis wall time includes start/polling overhead, with approximately one polling interval of quantization. Parsing throughput measures parse plus extraction, excluding database work. SQL time is DBAPI cursor execution time and excludes result hydration, ORM bookkeeping, and commit overhead. Stage times are not additive to SQL time because they can overlap it.

RSS is the Linux process high-water mark, including the API client and graph requests. Subsequent scan modes retain that high-water mark; this is not live heap usage or proof of a leak. CPU seconds are process CPU time, which includes API probes. Each workload is one trial on a shared host with 16 visible logical CPUs and approximately 31.3 GiB total RAM. Results are observations, not service-level guarantees.

Raw results and environment versions are saved in `scripts/benchmark_results.json`.

## Measured results

| Files | Entities | Cold scan s | Unchanged s | One changed s | Peak RSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 14,000 | 1.94 | 0.12 | 0.51 | 127 |
| 10,000 | 140,000 | 21.75 | 1.49 | 6.43 | 599 |
| 50,000 | 700,000 | 118.19 | 3.48 | 32.82 | 2696 |

Each file creates 14 normalized entities in this fixture. Total source bytes are 129,800 at 1,000 files, 1,308,800 at 10,000 files, 6,588,800 at 50,000 files.

| Files | Cold parse and extraction files/s | Cold resolve s | Cold commit s | Cold SQL s | Cold SQL calls | CPU s / wall s | DB / WAL MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 4531 | 0.09 | 0.77 | 0.52 | 8,839 | 1.94 / 1.94 | 9.3 / 9.5 |
| 10,000 | 5270 | 1.29 | 8.36 | 7.29 | 87,329 | 22.02 / 21.75 | 93.6 / 94.3 |
| 50,000 | 5123 | 4.73 | 46.89 | 42.26 | 438,215 | 119.66 / 118.19 | 469.4 / 472.3 |

CPU time near wall time indicates approximately one fully occupied logical CPU, not utilization of all 16 cores. Commit time includes ORM flush, dirty checking, and SQLite commit; SQL cursor time is reported separately and overlaps some stages. The unchanged path reports zero for the instrumented parse/resolve/changed-commit stages; it still performs file hashing, version queries, metadata flush, and a transaction commit.

| Files | Scan mode | Health and status p95 ms | Maximum ms | Dependency overview ms |
| ---: | --- | ---: | ---: | ---: |
| 1,000 | cold | 6.5 | 191.7 | 13.5 |
| 1,000 | unchanged | 4.4 | 5.8 | 11.6 |
| 1,000 | one_changed | 107.1 | 229.1 | 11.8 |
| 10,000 | cold | 7.5 | 1083.9 | 41.3 |
| 10,000 | unchanged | 46.2 | 491.0 | 39.5 |
| 10,000 | one_changed | 441.1 | 1044.2 | 213.8 |
| 50,000 | cold | 7.8 | 2246.7 | 1255.8 |
| 50,000 | unchanged | 12.3 | 355.1 | 158.9 |
| 50,000 | one_changed | 698.6 | 1934.4 | 1092.9 |

The dependency overview timing is a request after each scan, with a 200-node result. It is not a full call-graph benchmark. Tail latency during changed scans remains materially worse than the usual polling response time.

| 1,000-file mode | Original s | Updated s | Speedup |
| --- | ---: | ---: | ---: |
| cold | 5.32 | 1.94 | 2.7x |
| unchanged | 3.69 | 0.12 | 31.5x |
| one_changed | 3.70 | 0.51 | 7.3x |

Baseline comparisons use the same synthetic fixture and measurement harness. Single-run timings vary with host activity, allocation, garbage collection, and filesystem caching.

## Validation

All 56 backend regression tests pass. Tests cover existing extraction, call resolution, flow, and graph behavior plus unchanged-scan resolution avoidance, rollback on cancellation, concurrent duplicate submission, cancellation, shutdown, failure retry, existing-database index creation, cross-file flow targets, dependency overview equivalence, and graph backpressure with a responsive health route. The frontend TypeScript checks and production build validate the UI changes. Desktop frame time and interactive performance on a 50,000-file repository were not measured.

The sandbox's TestClient event-loop startup hung before serving requests. Tests and benchmarks ran successfully outside that restriction. The dependency emits a Starlette TestClient deprecation warning. The production frontend build also reports an existing JavaScript bundle above Vite's 500 kB warning threshold.

## Remaining limits and next improvements

1. Changed scans still use O(total entities) memory and perform full resolution, even for one changed file. This is conservative for correctness when imports, declarations, or inferred receivers change. Introduce affected-file resolution only with tests for importer invalidation, renamed/deleted exports, ambiguity, and framework classification. Unchanged scans still hash all eligible files and query analysis versions.
2. Full ORM entity hydration and commit can monopolize the GIL long enough to delay API requests. Use the stage measurements to evaluate lightweight resolution records and batched updates of fields that actually changed. Avoid loading persisted function flow JSON into passes that do not need it. A bounded local subprocess is a possible later step if hard API latency targets require CPU isolation; no distributed infrastructure is needed.
3. Call graphs and focused dependency traversals still load/build repository-wide state before applying the node limit. The single-request gate bounds concurrent construction, but one request can still consume substantial memory and CPU. The node limit does not independently cap the number of edges between retained nodes. SQL-guided traversal is the next graph improvement. Large individual file flows also need workload-specific profiling.
4. `/files` still returns the complete file metadata list. Frontend pagination bounds rendered rows, not response size or browser memory. Server pagination and path filtering would be appropriate if measured payload or browser memory becomes a problem. Symbol search is capped and uses substring matching, which does not benefit from a conventional name index.
5. Long transactions grow the WAL and serialize writers. Avoid committing partial analysis merely to shorten locks: that would expose inconsistent graphs and invalidate rollback guarantees. If contention becomes significant, stage results separately before an atomic publish. Long-lived readers can delay WAL checkpointing.
6. There is no automatic restart/resume, hard cancellation deadline, disk/memory budget, or durable job history. A bounded latest job per opened repository is retained in memory; process-pool workers and unbounded task queues were not added. Repeated high-water RSS alone does not establish a leak; use heap profiles and repeated heterogeneous scans before claiming one.

The appropriate operating model remains a single local analysis worker, one application process, and bounded graph requests. The tested 50,000-file case completes, but large changed repositories can still produce seconds of API delay and multi-gigabyte memory use. Resolution and graph query scope should be improved before promising consistently interactive performance for arbitrary large repositories.
