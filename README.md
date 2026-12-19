# CodeTrace AI

The **Change workbench** provides a durable conversation and evidence dossier for a
selected source snapshot. Run trace, coverage and change agents to capture evidence,
fill missing draft sections and update agent-owned proposals. Your edited fields are
preserved. Agents propose source-code corrections; they do not modify software files.
Review automated content, save the dossier and submit it to the local review queue.
Submission freezes an exact dossier version; approval binds to it. Further changes require a new draft revision.
Submitted conversation contents are included in the version digest. Older versions that
did not retain them disclose that gap. Recovery refresh preserves unsaved dossier edits
until you save or explicitly discard them.
Conversation, evidence graph, AG Grid and imported changes have separate views.

Set `CHANGE_DB_PATH`, `CHANGE_MAX_CASES` and `CHANGE_MAX_BYTES` in root `.env.local`
for durable SQLite storage and capacity. This queue is shared by active local review
sessions and survives their expiry; it does not provide enterprise accounts or independent
sign-off. Protect its database/WAL as source evidence. AI-disabled mode provides explicit
deterministic evidence summaries, without claiming model analysis or passing tests.

Approved dossiers can be downloaded with evidence and audit history. External change-ticket
creation is not configured: its UI action is disabled and its API returns 501 after approval.
Existing approved ALM relationship actions remain separate under advanced controls.

The application shell uses [Siemens Industrial Experience React](https://ix.siemens.io/docs/home/installation/react), with light/dark themes, managed-source selection, graph exploration and an evidence-grounded companion. Current verification and limitations are in [current audit status](docs/audit-status.md).

Local-first source analysis, dependency graphs, quality checks, static security patterns, and explicit OSLC lifecycle links. The browser submits supported UTF-8 source files to a local FastAPI service. No external database server, cloud account, or access token is needed for local folders.

## Install on Windows

Prerequisites: Python 3.10+ and Node.js 22.19+ (22.x), 24.x or 26+ with npm on PATH. Node 24 is recommended for development. Git is required for remote Git/GitLab ingestion and local revision evidence. Use a real Python installation, not the Windows Store app-execution alias.

Frontend dependencies use npm and the committed `frontend/package-lock.json`. Run `npm ci` from the `frontend` directory. On Windows, use `npm.cmd ci` if PowerShell blocks `npm.ps1`. If npm reports `EUSAGE` with missing or invalid lock entries, update to this branch's repaired package manifest and lockfile together; avoid bypassing peer checks with `--force` or `--legacy-peer-deps`.

```powershell
Set-Location D:\path\to\codetrace-ai
Set-ExecutionPolicy -Scope Process Bypass
.\install.ps1
# Optional: .\install.ps1 -PythonPath C:\Python312\python.exe -Dev
.\start.ps1
```

The installer creates `.venv`, installs the local backend/core and locked frontend dependencies, and copies `.env.local.example` to `.env.local` only if it does not exist. It preserves existing configuration. Review `.env.local` before starting.

`start.ps1` launches both services in the background, checks readiness, and prints the actual URLs. Defaults are the frontend at `http://127.0.0.1:3001` and API docs at `http://127.0.0.1:8009/docs`. Use `-NoBrowser` to skip opening a browser. Logs are written under `LOG_DIR`.

```powershell
.\stop.ps1
```

For foreground debugging, run `start-backend.ps1` and `start-frontend.ps1` in separate terminals. The frontend launcher invokes Node/Vite directly so a blocked `npm.ps1` shim does not prevent startup. Batch compatibility: `start.bat setup`, `start.bat`, and `start.bat stop`.

## Install on macOS or Linux

Install Python 3.10+, its venv support, Node.js 22.19+ (22.x), 24.x or 26+, npm, and optionally Git. From the checkout:

```bash
bash install.sh              # add --dev for Python test dependencies
bash start.sh                # Ctrl+C stops both services
```

Set `PYTHON=/path/to/python3` to select an interpreter. Scripts anchor paths to their own checkout. Docker deployment is not provided; use the maintained native installers.

## Configure Ollama and graph agents

Open **Administration → Connect Ollama REST** and start a review session. Enable
Ollama, enter its REST URL, optional API key, key header, installed chat model and
embedding model (default `nomic-embed-text`). Use **Save and discover models**,
select models, then **Save and test chat + embeddings**. Models are not downloaded
by this app. Blank key input preserves an existing key; use the explicit removal
checkbox to remove it.

The configured central `AI_BASE_URL` is allowed automatically. For another endpoint,
register its exact base in root `.env.local`, for example
`AI_ALLOWED_BASE_URLS=["https://models.example/ollama"]`, then restart. Native operation
URLs such as `/api/chat` are normalized to their base; proxy prefixes are preserved.
Keys support Bearer `Authorization`, `api-key`, or `Ocp-Apim-Subscription-Key`.

Profiles belong to the current review session. Keys are never returned or stored
in browser storage. Memory profiles disappear with the session/process. SQLite
profiles are encrypted using a key derived from the client's unpersisted session
token, shared across workers on one host, and removed with session end/expiry.
This session mechanism is not enterprise account authentication or RBAC.

Synchronize a source, then use **Contextual graph search** for lexical/hybrid
retrieval. Semantic search reports its bounded candidate index; it is not a full
vector-database search. Select results or use **Explore highlighted context** to
traverse evidence. Choose Trace explorer, Coverage reviewer or Change analyst in
the companion. The model can execute allowlisted search, inspect, directed-traverse,
coverage and similarity tools. Expand **Agent execution** to inspect steps and
highlight their evidence. Unsupported model calls/invalid citations/budget exhaustion
fall back to explicit evidence. Agents cannot execute shell commands or modify ALM
links; the existing reviewed approval flow remains responsible for writes.

The total agent deadline is `AI_AGENT_DEADLINE_SECONDS` (default 120 seconds).
`AI_TIMEOUT_SECONDS` (45) bounds individual network waits; it is not the browser's
whole-agent deadline. Optional embeddings use `AI_RETRIEVAL_TIMEOUT_SECONDS` (15),
and planning reserves `AI_FINAL_ANSWER_RESERVE_SECONDS` (15) for one final JSON
answer attempt without tools. All phases share the original total deadline.
The final attempt can also repair malformed answer formatting once; it cannot
execute more tools or weaken citation checks. Native token truncation is reported
as `AI_MAX_OUTPUT_TOKENS` exhaustion. Increasing a timeout does not establish that
the configured model supports the required API or output contract.

Model answers must contain `answer` with observed `[E#]` references and
`citation_ids` (not `citations_ids`). Returned model citations identify references
actually used inline; `observed_resources` retains the wider retrieved context.
Unavailable/invalid models still produce an explicitly labeled, length-bounded
observed-evidence summary. Synchronous cancellation remains cooperative; a browser
timeout does not terminate a blocked backend operation or certify model success.

After updating an existing installation, stop CodeTrace, run the installer to
refresh dependencies while preserving `.env.local`, and start it again. Configure
the URL and exact installed model on each machine. No model test runs during
installation or startup. Read [testing.md](docs/testing.md) for offline checks and
the separate, optional live-model validation.

For architecture, limits and API contracts see [technical design](docs/TSD.md).

## Configuration

Supply-chain advisory lookup is opt-in. Set these keys in root `.env.local`, then restart and synchronize:

```dotenv
VULNERABILITY_PROVIDER=disabled
VULNERABILITY_API_URL=
VULNERABILITY_REQUIRE_HTTPS=false
VULNERABILITY_TOKEN_ENV=CODETRACE_VULNERABILITY_TOKEN
VULNERABILITY_KEY_HEADER=Authorization
```

Leave the provider disabled until the customer service is configured and verified. For an OSV-compatible customer service, set `VULNERABILITY_PROVIDER=osv-compatible` and its exact batch-operation URL. Public OSV (`https://api.osv.dev/v1/querybatch`) is a testing option only; there is no default endpoint, redirect following or public fallback. Store an optional token in the named private environment variable or `.env.local`; `Authorization` uses Bearer authentication, and `api-key` / `Ocp-Apim-Subscription-Key` send the raw token.

The adapter posts `{"queries":[{"package":{"purl":"pkg:npm/example@1.0.0"},"version":"1.0.0"}]}` and requires one ordered `results` entry per query, with optional `vulns:[{"id":"CUSTOM-123"}]`. Other API contracts require a separate adapter; changing the URL alone does not establish compatibility. `VULNERABILITY_TIMEOUT_SECONDS`, `VULNERABILITY_MAX_RESPONSE_BYTES` and `VULNERABILITY_BATCH_SIZE` bound execution. Disabled, skipped, partial and failed checks remain explicit in snapshot evidence and the supply-chain page. No advisory query runs when disabled. Enabling sends versioned component identities to the configured service; source files and credentials are excluded from snapshot results.

Generated npm inventory preserves SPDX license expressions, package URLs, supported SRI archive hashes and resolved peer dependencies. Hashes are supplier/lockfile assertions, not verification of installed or built bytes. Python, other ecosystems and workspace links still require an externally generated SBOM through the managed source's `sbom_path`. Source-to-package runtime binding and a license compliance verdict remain outside this inventory's scope.

One root `.env.local` configures the backend, frontend dev/preview server, launch URLs, review sessions, and source limits. It is ignored by Git. `.env.local.example` documents supported keys; `config/defaults.json` centralizes shared defaults.

Set `SOURCE_FOLDER=D:/Projects/MySoftware` in `.env.local` to analyze that
folder through the default managed workspace. Any readable local folder can be
selected; it does not need to contain this application or be a Git checkout.
Relative paths resolve from the application checkout. Restart both services
after changing it. The folder is checked when synchronizing, so an unavailable
folder produces an explicit error without scanning another directory.
An explicit `MANAGED_REPOSITORIES` JSON catalog takes precedence over
`SOURCE_FOLDER`; remove that override to use the single-folder setting.
For a catalog entry, relative `manifest_path`, `sbom_path` and `sbom_lockfiles`
resolve inside its selected repository, including a cloned Git repository.
`SOURCE_EXTENSIONS` and `SOURCE_EXCLUDES` configure the supported UTF-8 artifact
selection; file/byte/graph limits remain configurable. A folder scan reports
skipped unsupported/non-UTF-8 files and excluded directories in result metadata.
Selecting a folder does not execute its code, install its dependencies or change
its files. Binary documents and OCR are not parsed by this source scanner.
Python environments containing `pyvenv.cfg` are excluded from managed folder
scans even when they have a custom directory name. Increase `MAX_LOCAL_FILES`
and the documented byte/graph limits explicitly for larger project folders;
exceeding a limit reports an error rather than returning a partial graph.

Precedence: process environment > root `.env.local` > root `.env` (legacy) > defaults. Restart both services after editing. Backend loading is independent of the current working directory. Vite also supports its standard mode-specific env files; avoid them when the backend must share the same settings.

If startup reports an invalid configuration, run `.venv\Scripts\python.exe backend/local_config.py` from the checkout. Diagnostics name the invalid setting without printing its value or the full settings dictionary. Check both `.env.local` and process environment overrides. `HOST` is a bare hostname/IP such as `127.0.0.1`, with no scheme, port or path. `AI_BASE_URL` is a complete HTTP(S) URL; `AI_ALLOWED_BASE_URLS` is a JSON array of complete URLs. AI connections allow HTTP by default (`AI_REQUIRE_HTTPS=false`); set `AI_REQUIRE_HTTPS=true` to require HTTPS for central and session AI endpoints, including loopback. The configured scheme is preserved. `AI_PROVIDER=ollama` selects the native Ollama API for the explicitly configured local or remote endpoint; `openai-compatible` selects the legacy companion's OpenAI-style contract. Additional session AI bases still need central registration. `OSLC_PUBLIC_BASE_URL` may be left blank to derive it from the host and backend port. Remote Git/OSLC/CI connections retain their HTTPS rules; credentials belong in named secret variables or the session AI settings, never embedded in a URL.

Configure local Ollama with, for example, `AI_BASE_URL=http://127.0.0.1:1434` and the exact installed `AI_MODEL`. No model is downloaded automatically. Loopback hostname aliases retain the configured port and proxy path. The embedding-model default comes from `AI_EMBEDDING_MODEL`; the change workbench's request timeout follows `AI_AGENT_DEADLINE_SECONDS` plus `CONTROL_REQUEST_TIMEOUT_SECONDS`, rather than a fixed browser timeout. Restart services after changing root settings; existing session overrides remain separate.

For gateways without `GET /api/tags`, set `AI_DISCOVERY_ENABLED=false` or disable **Discover installed models** in the session's AI settings. Enter exact model names directly. **Save and test chat + embeddings** reports discovery separately; a missing discovery route (404/405) does not prevent testing chat. Authentication failures remain errors. Connectivity success does not verify native tool support: the UI preserves this warning, and agent execution validates tool calls and citations. Failed model execution retains observed relationship evidence; malformed embedding numbers fall back to lexical search.

| Setting | Default | Purpose |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | Backend and frontend bind address; keep loopback for local use |
| `BACKEND_PORT` / `FRONTEND_PORT` | `8009` / `3001` | Distinct service ports; no silent port fallback |
| `CORS_ORIGINS` | derived from frontend | Optional JSON list of allowed browser origins |
| `MAX_LOCAL_FILES` | `500` | Maximum submitted source files |
| `MAX_LOCAL_PAYLOAD_BYTES` | `10000000` | Maximum UTF-8 source content per request |
| `MAX_SOURCE_FILE_BYTES` | `2000000` | Per-file limit; oversized sources are rejected explicitly |
| `SOURCE_EXTENSIONS` / `SOURCE_EXCLUDES` | parser defaults | Optional JSON lists replacing extensions/directory exclusions |
| `GITLAB_ALLOWED_HOSTS` | `["gitlab.com"]` | Allowed GitLab hosts |
| `GITLAB_CLONE_TIMEOUT_SECONDS` | `60` | Git subprocess timeout |
| `SECURITY_MAX_FINDINGS` | `200` | Returned finding limit; totals/truncation remain visible |
| `GRAPH_PREVIEW_NODES` / `GRAPH_PREVIEW_EDGES` | `100` / `220` | Bounded browser graph preview |
| `MAX_TRACE_MANIFEST_BYTES` | `1000000` | Lifecycle manifest bound |
| `MAX_GRAPH_NODES` / `MAX_GRAPH_EDGES` | `50000` / `100000` | Extraction and trace graph growth limits |
| `CONTROL_REQUEST_TIMEOUT_SECONDS` | `15` | Browser configuration/session/decision request deadline |
| `REVIEW_PREVIEW_ITEMS` | `100` | History preview items per array; memoized and rendered on demand |
| `STARTUP_TIMEOUT_SECONDS` | `30` | Windows service readiness deadline |
| `REQUEST_TIMEOUT_SECONDS` | `120` | Browser analysis deadline and server result-acceptance deadline |
| `SESSION_IDLE_SECONDS` / `SESSION_MAX_SECONDS` | `1800` / `28800` | Idle timeout and absolute session lifetime |
| `MAX_SESSIONS` / `MAX_REVIEWS_PER_SESSION` | `32` / `10` | Review capacity |
| `MAX_REVIEW_STORAGE_BYTES` | `50000000` | Combined retained serialized review results |
| `MAX_CONCURRENT_ANALYSES` | `2` | Concurrent review analyses; excess requests return 429 |
| `UPLOAD_DIR` / `TEMP_DIR` / `LOG_DIR` | `data/uploads`, `temp`, `logs` | Paths relative to the checkout |

Use JSON arrays for list settings, not comma-separated strings. `PORT` remains a backend compatibility alias; use `BACKEND_PORT` for new configuration. Old `VITE_HOST`/`VITE_*_PORT` overrides are replaced by the shared settings above. The old database, Redis, Neo4j, JWT, and webhook keys were removed from the template because the active app does not use those services. API routes remain relative; production hosting must proxy `/api` to the backend. `npm run preview` uses the same configured proxy.

## Documentation

- [Functional requirements](docs/FRS.md)
- [Technical design](docs/TSD.md)
- [Graph and OSLC contracts](docs/trace-knowledge-graph.md)
- [Testing and live integration checklist](docs/testing.md)
- [Current audit status](docs/audit-status.md)
- [VS Code agent contract](docs/vscode-agent.md)
- [Contributing](CONTRIBUTING.md)

## Review and session workflow

Source overview, Quality assessment, Security patterns and lifecycle domains use
one workspace snapshot. Synchronize the configured source once to populate its
graph, source metrics and static security findings. Source and domain pages lead
with their own Overview, Assessment or Findings, with separate Graph and Data grid
sub-tabs using the same selection and companion. Search
and agent planning start in the selected domain and can follow cross-domain
evidence. A security finding selects its file for graph inspection and agent
explanation. Decisions made in review history also update the active snapshot.

Use **Analyze a different folder** in Source overview to replace the active
workspace with an uploaded-folder graph and its assessments. Synchronizing the
configured source restores its managed lifecycle connections. Uploaded folders
do not inherit lifecycle links from a different source. Graph layout, selection
and pins persist while navigating views of the same snapshot; a different
snapshot or ended session clears the associated evidence.

1. Select a folder and analyze it. Dependency/build folders and unsupported files are filtered before reading/uploading; the UI reports the skipped count.
2. Inspect the result and enter review notes. Every result begins **pending**.
3. Approve or reject that exact result. Decisions are final; rerun analysis for a new review.
4. Download an approved result with its audit history and digest. Server-side export refuses pending/rejected reviews.

The session bar displays remaining time, an explicit keepalive, review history, and an end-session action. Reading session status/history does not prolong idle time; analysis/review actions do. Absolute expiry cannot be extended. History lets you recover results after navigation or a timed-out response. Ending/expiring a session clears server-held reviews. A browser reload loses its in-memory session token; old server data expires automatically.

This is a local reviewer workflow, not authentication, independent sign-off, or certification that code is correct. Session tokens isolate browser sessions. `SESSION_STORE=memory` is the default and requires **one backend process/worker**. Set `SESSION_STORE=sqlite` and a shared `SESSION_DB_PATH` on private local disk for multiple workers on one host. SQLite reviews survive worker restarts until session end or expiry; ending a session deletes its reviews. Restrict file access and include the database/WAL in your storage protection and backup policy. SQLite is not a distributed multi-host session service. Export records before ending their session.

Git clones run with isolated user/system configuration, templates, hooks, credential helpers and environment. A private managed repository can name `token_env`; host credential helpers are deliberately unavailable. Local repository administration and the Git executable remain trusted.

Managed snapshots automatically inventory supported npm v2/v3 lockfiles (`sbom_lockfiles`, default root and frontend package-lock.json), without installing or executing packages. Set a managed repository's `sbom_path` to import CycloneDX JSON 1.4–1.6 or SPDX JSON 2.2–2.3 instead. Components and declared dependency edges appear in the SBOM graph domain. After approving the graph, `GET /api/v1/workspace/sbom/{review_id}` with the session header exports the inventory. This is supplier/lockfile evidence, not a built-artifact attestation, vulnerability scan, complete cross-ecosystem inventory or license compliance verdict.

Network TRS providers use a durable cache (`TRS_INCREMENTAL`, `TRS_CACHE_PATH`). Replay checks the exact saved event and base identity, dereferences changed resources, retains deletion tombstones, and replaces a complete checkpoint atomically. Missing continuity or a changed base triggers a full rebuild; bounded/incomplete rebuilds never replace the last complete checkpoint. CI follows same-endpoint Link pagination up to `CI_MAX_PAGES` / `CI_MAX_RUNS`; bounded windows are reported as partial.

The review center provides contextual link proposals for centrally configured network providers with `allow_writes=true`. Approve the managed snapshot, choose existing source/target resources and a supported predicate, prepare a strong ETag, approve/reject the proposal, then apply the approved link. A stale ETag becomes a conflict. Timeouts become unknown outcomes and require read-only reconciliation before preparing any further write. This workflow is session-bound and records an audit history; it does not provide independent reviewer authentication or vendor certification. Only test against disposable ALM resources until your provider profile is verified.

For existing PostgreSQL schemas, back up first, run `python backend/database/migrations.py` to list pending versions, then `python backend/database/migrations.py --apply` in your configured environment. The transactional migration widens resource IDs/predicates and adds graph-scoped hashed identity uniqueness and endpoint foreign keys. Existing duplicate/dangling graph data causes rollback and must be reconciled explicitly. Bootstrap creates missing tables; it does not migrate existing columns. No migration runs automatically during app startup.

Requests fail fast when capacity is full. A browser timeout cancels waiting, not Python execution. The backend discards results past the configured deadline; an individual parser operation cannot be interrupted mid-file. Git has its own subprocess timeout but no clone disk quota. These bounds are suitable for a local tool, not a hostile multi-tenant service.

## API and limitations

Live OpenAPI: `/docs`. Source endpoints remain available for programmatic analysis independently of the browser review workflow:

- `POST /api/v1/graph/local`, `/graph/local/analyze`, `/graph/gitlab`
- `GET /api/v1/graph/configuration` (public limits only)
- `POST /api/v1/quality/local`, `/security/local`, `/agent/context`
- `POST /api/v1/trace/materialize`, `/trace/query`, `/trace/jsonld`
- Session/review endpoints under `/api/v1/review` (see OpenAPI)

GitLab sources accept HTTPS project URLs; self-hosted instances require adding their hostname to `GITLAB_ALLOWED_HOSTS`. Programmatic GitLab clones do not use host credential helpers. For private access, configure a managed Git source with `token_env` and synchronize that source; the plain GitLab URL endpoint has no credential-input contract. [Lifecycle manifests](docs/trace-knowledge-graph.md) add explicit requirement/test/product links. [Agent integration](docs/vscode-agent.md) describes the source-context contract.

### Analysing any codebase

CodeTrace analyses a folder as it is checked out: no build, compiler or package
download is needed. What each language yields:

| Language | Extraction | Resolved to real files/symbols |
| --- | --- | --- |
| C, C++ | Tree-sitter: namespaces, types, functions, parameters, locals, macros, includes, inheritance, `new` | `#include` via the including file, the repo root, CMake / `compile_commands.json` / `.vcxproj` include directories, then a unique (or nearest) path suffix; system headers become one shared node each. Calls via lexical scope, `using namespace`, typed receivers, inherited members and macros; prototypes link to definitions (`implemented_by`). |
| C# | Tree-sitter: namespaces, types, members, properties, usings, `new` | `using` (incl. aliases and `using static`) to one canonical namespace node; static calls through type names; member calls through declared/`var` types of locals, parameters, fields and properties, including base classes. |
| Python | AST with symbol tables | Imports and intra-module calls. |
| JavaScript / TypeScript | Lexical | Relative imports with extension and `index` inference, `.js`→`.ts` ESM imports, `tsconfig`/`jsconfig` `baseUrl` and `paths`, workspace packages by `package.json` name; packages and assets are labelled. |
| Java, Kotlin, Scala, Groovy | Lexical | Imports to the file declaring the type (`package` + file name); wildcard imports to package nodes. |
| Go | Lexical | Imports to package directories through `go.mod`. |
| Rust | Lexical | `mod`, `crate::`/`self::`/`super::` paths and workspace crates. |
| Ruby, PHP | Lexical | `require_relative`, includes and PSR-4 `use` through `composer.json`. |
| SystemVerilog, Verilog, IP-XACT | Structural | See below. |

Build manifests become project nodes: Visual Studio `.sln`, MSBuild
`.csproj`/`.vbproj`/`.fsproj`/`.vcxproj` (project and NuGet references, file
membership, include directories) and CMake targets (sources, include directories,
`target_link_libraries`). Project-defined specifier macros (`DLLEXPORT`, `FMT_API`)
and namespace block macros (`LIB_BEGIN_NAMESPACE`) are expanded before C/C++ parsing,
keeping line numbers, so they no longer hide declarations.

Resolution is precision-first: an edge is added only when the target is unique, and
every edge records how it was resolved (`resolution`). Anything else stays an explicit
`external_symbol` with a `reason`: `system_or_external`, `external_package`,
`external_namespace`, `external_library` (no analysed file declares the name),
`asset`, `ambiguous` or `not_resolved`.

Folder scans honour nested `.gitignore` files, skip common dependency/build/cache
folders for every ecosystem (`node_modules`, `vendor`, `.venv`, `target`, `bin`/`obj`,
`.gradle`, `.next`, `Pods`, `CMakeFiles`, ...) and skip generated or minified files
(`*.min.js`, `*_pb2.py`, `*.pb.go`, `*.Designer.cs`, "Code generated ... DO NOT EDIT"
banners, lock files). Oversized and non-UTF-8 files are skipped instead of failing the
whole analysis. Every skip is counted in `metadata.skipped` with examples in
`metadata.skipped_examples`, and the browser shows the same breakdown. Set
`SOURCE_RESPECT_GITIGNORE=false` or `SOURCE_SKIP_GENERATED=false` to analyse those
files too.

Default limits fit repositories of up to about 10,000 source files. As a reference,
3,700 mixed C/C++/C#/TS/Java/Go/Rust files produced 165,000 nodes and 292,000 edges in
about 18 seconds with 0.8 GB of memory. For larger monorepos raise `MAX_LOCAL_FILES`,
`MAX_LOCAL_PAYLOAD_BYTES`, `MAX_GRAPH_NODES` and `MAX_GRAPH_EDGES` together, or analyse
a sub-folder.

Measured on public repositories (share of in-repository references that resolve;
platform and third-party references excluded):

| Repository | Files | Imports / includes | Calls |
| --- | ---: | ---: | ---: |
| redis (C) | 1,007 | 84% | 95% |
| fmt (C++) | 92 | 81% | 51% |
| eShop (C#) | 580 | 100% | 36% |
| excalidraw (TS monorepo) | 880 | 99% | n/a |
| okhttp (Kotlin/Java) | 697 | 100% | n/a |
| gin (Go) | 99 | 90% | n/a |
| ripgrep (Rust workspace) | 119 | 85% | n/a |

C++ call resolution is lower on template-heavy code because overloads and template
arguments are not type-checked; C# member calls through untyped or chained
expressions, extension methods and LINQ stay unresolved. Non-C-family languages
resolve imports, not calls.

Hardware design sources are read structurally. SystemVerilog and Verilog files (`.sv`, `.svh`, `.v`, `.vh`) yield modules, interfaces (with modports), programs, packages, classes, functions/tasks, ports with direction and type, parameters/localparams, package imports, class inheritance and module/interface instances with their parameter overrides and named or positional port connections. IP-XACT XML (IEEE 1685-2009/2014/2022 and SPIRIT 1.x) is detected by its namespace, so other `.xml` files stay excluded; components contribute ports, bus interfaces (mode, bus type, port maps), parameters, the HDL module named by their instantiation/view and their file-set sources, and designs contribute component instances and interconnections. An instance or reference is linked only to an unambiguous definition (same file, then same directory, then a unique name); otherwise it remains an unresolved external symbol. Macros, `ifdef` branches and generate conditions are not evaluated, and no simulator, preprocessor or synthesis tool is run. XML with DTD or entity declarations is rejected.

Native analysis does not compile projects or evaluate function-like macros, build conditions, type aliases, template instantiation or virtual dispatch; build metadata is read as described above, without evaluating conditions or variables other than the source-directory ones. Deferred lambda calls are omitted. Syntax recovery produces a partial result and suppresses the overall quality grade. If a grammar is unavailable, the structural fallback reports a warning. Other languages use lexical symbol extraction. The typed Python architecture audit remains Python-only. Cross-module resolution and complete package-cycle detection remain incomplete. Security checks are limited static patterns, not a complete vulnerability/SBOM scanner.

## Verification and cleanup

```powershell
.\install.ps1 -Dev
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm test -- --run
npm run build
```

On macOS/Linux use `.venv/bin/python` and the same npm commands. Run the core/API and frontend checks locally on each supported operating system.

To verify a clean-machine install end to end, run `python scripts/verify_clean_install.py`
on each operating system (or from any CI runner). It copies the checkout without
`.venv`, `node_modules`, data or local settings to a temporary folder, installs it with
`install.ps1`/`install.sh`, and runs the backend tests, frontend type-check, lint,
tests and build. Hosted Actions workflows and the obsolete remote-analysis CLI have been removed.

To uninstall development dependencies, stop the services and remove only this checkout's `.venv` and `frontend/node_modules` directories. Generated `frontend/dist`, `.runtime`, and log directories may also be removed. Keep `.env.local` if you want to preserve your settings; deleting these folders does not uninstall system Python or Node.js.

## Optional PostgreSQL schema bootstrap

The active local-first API uses configurable memory/SQLite reviews, SQLite OSLC publication and a durable TRS cache. PostgreSQL tools prepare the legacy ORM schema; they do not switch the active app to PostgreSQL.

Set `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and optional `POSTGRES_CONNECT_TIMEOUT_SECONDS` in root `.env.local`. No password is supplied by default. The configured user must have permission to create the database, or an administrator must create it first.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-postgres.txt
.\.venv\Scripts\python.exe backend/setup_postgresql.py
.\.venv\Scripts\python.exe backend/database/migrate_enhanced.py
```

These scripts create missing tables/indexes without sample records. They do not upgrade existing columns. Use the explicit versioned runner in [Technical design](docs/TSD.md) to migrate existing columns; verify against a disposable PostgreSQL instance before deployment.

Graph controls support child collapse/expand, context expansion, background-click highlight clearing and reset. Companion similarity uses label and directed-neighbor feature overlap; it does not assert semantic equivalence. Recommendations identify missing supported links and incomplete providers. See [audit status](docs/audit-status.md) for validation boundaries.

Graph resources use classification colors and type glyphs with domain rings and an enlarged selection outline. Force network is the initial layout; hierarchical, circular, concentric and grid layouts remain available. Expand Traversal & layout controls to traverse upstream, downstream or both directions over 1–6 hops. Choose containment hierarchy or code/lifecycle evidence separately to avoid treating a shared container as impact evidence.

Current graph review results and known limits are consolidated in [audit status](docs/audit-status.md).

### Agent administration and graph tables

Open **Administration** to edit the system prompt and registered tool selection for each graph agent, tool descriptions, and legacy companion instructions. Save AI connection applies these changes to subsequent runs in your review session; restore agent and tool defaults preserves the connection and saved key. Configuration is session-owned and removed with the session. This local admin module does not add account-based administrator authorization. Runtime citation validation, registered tool implementations/parameter schemas, read-only restrictions and execution budgets remain enforced. Custom shell/HTTP tools cannot be registered from the form.

The Data grid sub-tab uses AG Grid Community, separate from the Graph and page assessments. Resources and Relationships switches provide sortable/filterable columns, resizable headers and pagination. Enable **IDs & properties** for resource identifiers and raw JSON. Relationship rows include links incident to the filtered resource set; selecting one opens the inspector for its source resource. Filtering uses the immutable review snapshot and does not change graph data. AG Grid loads on first opening Data grid and preserves its state when switching evidence tabs. The Agent & inspector button opens or hides the companion without replacing the active panel.
### Supply-chain lineage

Synchronize a managed source, then open **Supply-chain lineage**. npm lockfiles v2/v3 are inventoried automatically from the configured `sbom_lockfiles`; use `sbom_path` for CycloneDX JSON 1.4–1.6 or SPDX JSON 2.2–2.3. Folder uploads do not import SBOMs. Existing snapshots need synchronization to acquire the new application-root evidence.

Choose **Dependencies**, **Dependents**, **Shortest dependency path**, or **Full inventory**. Filter the root and target selectors by package name, version, purl or lockfile identity. Traversal uses every recorded dependency in the retained snapshot, independently of the graph explorer's hop limits, and terminates safely on cycles. Path mode shows one shortest directed path; an absent path means no path was recorded, not that a component is unused.

The **Lineage graph** provides hierarchical/force layouts, zoom, fit, pause and node inspection. **Data table · AG Grid** is separate and contains all matching resources and dependency relationships. The canvas and SVG diagram show at most 200 nodes and 500 edges; counts disclose any truncation. After approving the snapshot in **Review center**, export the diagram as SVG or the complete analysis as JSON. Exports recheck server approval and session ownership, then verify the returned snapshot digest.

Arrows mean **consumer → dependency**. Repository inventory membership never creates a dependency shortcut. Application roots come only from declared npm root dependencies (including development/optional dependencies), CycloneDX metadata-root dependency assertions, or SPDX document `DESCRIBES`/`DESCRIBED_BY` relationships. CycloneDX references back to a metadata-only application root retain their direction and cycles. Without explicit root evidence, select a component as the starting point. Unresolved npm declarations produce a visible incomplete-lineage warning, with required/development/optional evidence retained in the snapshot, generated SBOM and JSON analysis export. Optional dependencies may be absent for the current platform or installation scope. Peer/workspace resolution and runtime reachability remain incomplete; these views do not assert vulnerabilities or exploitability.


### Custom group technology, cellular grouping and product-line optimization

Open **Source analysis → Product-line optimization** after analyzing any supported
configured folder. The custom `CT-GT-CELL-2` algorithm builds a file/function × unit
incidence matrix, alternates binary row/column ranks to a stable order (maximum
20 passes), and suggests cells using complete-link dependency overlap. It uses
its own deterministic traversal/clustering code; generic community detection and
LLM-generated savings are not used. Cells are candidates for human domain review.

Set `OPTIMIZATION_UNITS` in root `.env.local` or supply units in the page's JSON
controls. Each unit has an ID, exact relative `entrypoints`, optional `features`,
and a `kind` of `deployment` or `product_variant`. Explicit callable graph IDs can
be used as roots for resolved static call reachability. Declared FastAPI routes and
Python main-guard calls seed callable reachability within explicit unit dependency
closures; other frameworks and tool registries require explicit callable IDs.
No runtime execution is observed. Without units, directory groups
are disclosed as structural proxies. Unresolved entrypoints are reported instead
of being interpreted as proof of zero dependencies. Feature labels are not a
validated mandatory/optional/alternative/requires/excludes feature model.

The separate Projection, Incidence matrices, Refactoring candidates and Product-line
engineering views share the frozen source snapshot. Planning adoption and retained
wrapper lines are editable assumptions. Reduction counts cover eligible duplicate
fingerprints only; function consolidation does not imply file deletion. Tests and
fixtures are excluded from estimates by default, configured entrypoint files and
Python package initializers are protected, and overlapping declaration spans are
not counted twice. Parser coverage, unresolved calls and preview limits remain
visible. Python uses name-normalized AST fingerprints; C/C++/C# use exact parsed
declaration fingerprints. Other supported text languages still contribute file
incidence/exact-file evidence, but no unsupported callable-equivalence claim.

Approve the exact source snapshot before exporting full CSV matrices, call evidence,
analysis JSON and a receipt with artifact hashes. File-derived function incidence
is separate from resolved static callable reachability. No code is rewritten or deleted;
a projection is not measured performance, safe semantic equivalence, completed
refactoring or actual savings. Every proposal needs contract/security/transaction
review and a product-configuration test matrix.

For a read-only assessment and detailed HTML report outside the source folder:

```powershell
.\.venv\Scripts\python.exe scripts/product_line_analysis.py --source D:/Projects/App --output ../reports/app --exclude logs outputs
# Optional: --units-manifest path/to/units.json
# Optional authorized model advisory: --llm-env path/to/private/.env.local
```

A units file may be a ProductUnit JSON array, or a deployment manifest with
`services`/`workers` records containing `id` and Python `module` entrypoints.
Module file/package resolution must be unique; missing roots stay explicit.
The optional LLM stage uses the selected dotenv file's `OPENAI_API_KEY`,
`OPENAI_MODEL` and `OPENAI_BASE_URL` to review bounded metadata. Do not enable it
without authorization for the payload/destination. It never receives the dotenv
contents or determines numeric savings. Keys are not copied into source, logs or
reports; the report distinguishes advisory/failed/not-requested status.

Scan limits and exclusions are recorded in the receipt. Raw input digests are
retained separately from Python BOM-normalized text fingerprints. Source files
can change during a folder scan, so the report does not claim an atomic checkout.
Changing parser/fingerprint extraction requires resynchronizing old snapshots.


### Capability, feature and product classification

The optimization assessment accepts a repository-specific `product_context` and
OpenAPI JSON documents, with no built-in business domain or PMem service names.
Define a family, capabilities (id, label, description, owner), features
(capability_id, kind, requires/excludes, alternative_group, binding_time), and
products with selected feature IDs. Features map to relative `paths` selectors,
exact `function_ids`, and `operation_ids`. Path selectors use case-sensitive glob
matching over the complete relative path (`*` may cross directories). A path
mapping gives file-derived function evidence; an exact function mapping never
classifies its siblings. These are supplied declarations, not verified behavior.
Alternative groups require exactly one member per declared product. Constraint
checks do not build or test that product.

Open **Capabilities & features** after Run custom analysis. Upload at most eight
OpenAPI 3.x / Swagger 2.0 JSON documents (1 MB each). YAML must first be converted
to JSON. Paths, methods, operation IDs, summary and tags become contract evidence;
external references and server URLs are never fetched. Use a qualified operation
identity such as `contract-1:exportReport` when operation names overlap. Contract
mappings do not prove source handlers or runtime behavior. Supplied documents
may link text to feature IDs; text contributes to lexical proposals only.

**Request AI classification proposals** is opt-in. It uses the existing session
Ollama connection or centrally configured `AI_PROVIDER`, `AI_BASE_URL`, `AI_MODEL`,
`AI_TOKEN_ENV` and authentication header. For OpenAI-compatible endpoints use the
base through `/v1`; the operation is `/chat/completions`. No project credential is
copied automatically. Only bounded source names/declaration metadata, selected
operation metadata and feature definitions are sent, not full source, raw API
contracts, document bodies or keys. Missing feature models can receive provisional
AI taxonomy suggestions. Returned feature, artifact and evidence IDs are checked;
semantic correctness still requires review. Provider failure/invalid output is
reported explicitly and never becomes a verified mapping.

Adding a suggestion to **draft product context** does not approve it. Review the
JSON and rerun the assessment. The source approval gates export, not the truth of
feature classifications. AI proposals are ephemeral and excluded from export;
configured deterministic mappings, constraints and evidence are exported.
`OPTIMIZATION_PRODUCT_CONTEXT={}` in root `.env.local` supplies an optional central
model; empty context keeps classification unresolved. Restart after editing.

The read-only CLI supports `--product-context context.json` and repeated
`--openapi contract.json` options. Its optional `--llm-env` remains the separate
metadata advisory report stage, not automatic promotion of feature mappings.

Artifacts sharing the same configured feature set form explicit feature-profile groups with separate file/function counts. These groups and declared product-feature similarity are independent of deployment dependency cells.


Approved optimization exports now include the same standalone `report.html` and
`reduction-chart.svg` as the CLI, alongside complete matrices, call evidence,
analysis JSON and the artifact-hash receipt. The API and CLI share
`services/optimization_report.py`. When CLI context/units arguments are omitted,
the CLI uses the same central optimization settings as the API. A capability-only
model is supported for provisional feature discovery; existing capability IDs and
feature ownership references are included in the bounded model context.


The standalone HTML report is the business-facing assessment. It includes a
current/projected comparison, dependency heatmap, separate code-overlap
coefficients, before/after clustering matrix graphics, a cell-formation network and
file-cluster summaries. CSVs are optional supporting data. The code coefficient
measures shared declaration fingerprints, not semantic equivalence; bounded
comparison coverage is disclosed in the report. Cells still use configured
complete-link dependency overlap. No source modification is implied by ordering.


### Open the visual report inside CodeTrace

After loading a source snapshot, choose **Source analysis → Product-line
optimization → Open visual report**. The full visual assessment opens in an
in-app viewer with charts, similarity, clustering and cell-formation sections.
A separate analysis run or file download is not required. Pending snapshots can be
previewed with a draft label. **Export approved report & evidence** is available
inside the viewer after source approval; the server still enforces that approval.
Changing assumptions, product context or API contracts invalidates the cached
preview. Closing the viewer returns focus to its opening button.

The preview uses a session-owned POST endpoint and a sandboxed inline document
with no script/same-origin privileges, restrictive CSP and no external asset
requests. Supporting files are obtained through approved export, not iframe links.
The preview validates source snapshot/result identity and remains separate from
semantic approval of product classifications or realized savings.


### Projected reductions with LLM recommendations

Reports now show low/planning/upper removal charts and current, remaining,
removed and percentage quantities for files and source lines. Small percentages
retain four decimal places. Zero means no supported removal candidate; grouping
alone does not establish savings. Similarity cards show the set formula and a
worked measured example, or an explicitly labelled illustration if none exists.

**Include LLM recommendations** is enabled by default for report preview/export.
It uses the existing configured central/session AI provider and discloses the
bounded metadata sent. A fresh generation/export requests advisory explanations
of computed candidates; cached previews do not call the model again. Export can
therefore contain a newer advisory than preview. Candidate/evidence IDs are
validated, and the model cannot replace computed projection fields. A disabled,
unavailable or invalid model is labelled explicitly; deterministic recommendations
are never represented as a model answer. Uncheck the option for local-only output.
No project key or model endpoint is hardcoded or copied into configuration.
