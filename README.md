# SentinelFlow

**Self-healing engineering, with executable evidence.** SentinelFlow reproduces an incident, localizes its cause, proposes a patch, and independently verifies the result. Four specialized agents operate through an enforced DAG with a bounded verifier-to-patcher feedback edge.

The Mission Control UI is React 19 + TypeScript + Vite + Tailwind CSS. FastAPI serves REST, a resumable WebSocket stream, SQLite history, patch downloads, and the built frontend. No cloud service, account, API key, or database server is needed for the three bundled incidents.

## Run in one command

Prerequisites: **Python 3.10+** and **Node.js 22+ with npm**. Python 3.12 and Node 24 are used by the Docker images. Run from this workspace in a normal terminal; administrator privileges are unnecessary.

```powershell
python start.py
```

This creates `.venv/`, installs the pinned backend and locked frontend dependencies, builds the frontend, and serves the app at **http://127.0.0.1:8787**. Interactive API documentation is at **http://127.0.0.1:8787/docs**. Ctrl+C stops the server. SQLite lives in `data/sentinelflow.sqlite3`.

Subsequent starts can reuse the installed dependencies and build:

```powershell
python start.py --skip-install
```

Choose another available port with `--port 8788`. The launcher also adds that port to the permitted WebSocket origins. Port 8787 avoids Windows systems that reserve port 8000.

## What to click

Each incident card launches a real investigation in one click. Nothing in the terminal is prerecorded, and success is never assigned by the model.

| Incident | Actual fault | Independent acceptance tests | Expected repairs |
| --- | --- | --- | --- |
| Authentication bypass · Python/FastAPI | Interpolated SQLite query allows `admin' --` to bypass authentication and breaks on apostrophes | Valid login, wrong password, injection rejection, quote handling | 1 candidate, 4 tests pass |
| Reservation race · Python/asyncio | A yield separates a shared read/write; an inclusive guard oversells capacity | Concurrent consistency, capacity, zero capacity, empty batch | 2 candidates; first fixes race, real remaining failures drive boundary repair; 4 tests pass |
| Leaked secret & unsafe input · JavaScript/Node | Response exposes a dummy hardcoded key; negative, string and fractional quantities are accepted | Real Node calls from pytest covering valid arithmetic, no credential field, invalid quantities and prices | 1 candidate, 7 tests pass |

The FastAPI login fixture deliberately uses a tiny in-memory database with demo credentials to isolate SQL injection. It is a regression fixture, not a reusable authentication implementation.

Use **Custom incident** for Python source, pytest tests importing `app`, and CI logs. The included custom example demonstrates an additional, general `range(len(items) + 1)` repair. Zero-key mode supports these explicit transformations; unsupported code fails with a clear explanation. BYOK supports broader repairs within the same execution policy. Custom JavaScript submissions are currently rejected; the bundled Node scenario is fully executable.

Click any DAG agent for structured JSON. Inspect original/candidate code side by side, copy or download the unified diff, and watch baseline failures become verified candidate passes. **Run history** opens previous evidence or animates a replay of the durable journal. A replay executes no code and makes no provider call.

## Real execution architecture

```mermaid
flowchart LR
  B[Original source + immutable tests] --> S[Baseline sandbox]
  S --> T[TriageAgent]
  T --> A[AuditorAgent]
  A --> P[PatchAgent]
  P --> V[VerifierAgent]
  V -->|Failed tests / critical findings, max 3 attempts| P
  V -->|Tests pass + no critical findings| OK[Verified patch artifact]
  T -. persisted events .-> DB[(SQLite WAL)]
  A -.-> DB
  P -.-> DB
  V -.-> DB
  DB --> WS[Resumable WebSocket / REST replay]
```

- **TriageAgent** extracts test names, exception classes, locations, category and incident context into a Pydantic schema. It receives the actual baseline output, along with supplied logs.
- **AuditorAgent** uses Python AST inspection and JavaScript security patterns. Findings include line numbers, evidence, severity and rule IDs for SQL injection, command-execution sinks, credential literals, information disclosure, yields in updates, boundary checks and input validation. This is focused analysis, not a comprehensive SAST scanner.
- **PatchAgent** performs localized deterministic edits or requests a validated `PatchProposal` from the configured provider. The cumulative artifact is a real `difflib.unified_diff`, applicable from the original file. Tests are never modified by this agent. A risk score is an agent estimate, not a calibrated security probability.
- **VerifierAgent** writes a fresh temporary project for every baseline/candidate, performs `py_compile` or `node --check`, and launches **actual pytest** in an isolated Python subprocess. Node assertions execute the real JavaScript module. It streams bounded stdout while running and records process exit code, timing and passed/failed/skipped test counts. Empty and skipped-only suites cannot pass. Remaining critical static findings veto acceptance even if tests pass.
- **ExecutionGraph** validates the acyclic dependency graph and enforces prerequisites at every transition. A failed verification invalidates Patch/Verifier descendants and routes actual output back into the next candidate. Three total candidate attempts is a hard budget; the loop never invents a successful outcome.
- **SQLite** is the source of truth for runs and sequence-numbered events. WAL, foreign keys, transactional sequence allocation and indexed history support replay and recovery. In-flight runs become `interrupted` on restart. A service shutdown or operator cancellation terminates active verification and records a terminal outcome.

## Bring your own model

Open **Model connection**, select **Bring your key**, choose a preset or enter a custom base URL and model. The adapter uses **`POST {base_url}/chat/completions`**, bearer authentication, `response_format: {type: "json_object"}`, and validates the response against the exact `code`, `rationale`, `risk_score` schema.

| Provider | Base URL | Model |
| --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | Your enabled model, e.g. `gpt-4o-mini` |
| Gemini compatibility API | `https://generativelanguage.googleapis.com/v1beta/openai` | Your enabled Gemini model |
| OpenRouter | `https://openrouter.ai/api/v1` | Your enabled routed model |
| Agnes / other gateway | The gateway's OpenAI-compatible base URL | The gateway's advertised model ID |

Model availability and JSON-mode support depend on the provider. Non-compatible responses fail explicitly. No provider key is bundled. External paid-provider calls are optional and are not part of the zero-key test suite.

Alternatively set `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` in the environment and choose BYOK mode. A blank UI key uses the server key. The launcher loads optional `.env` values; copy `.env.example` to `.env` if useful. Never commit it.

Retries cover timeouts/network failures and HTTP 408/429/500/502/503/504, with bounded exponential backoff and capped `Retry-After`. Three consecutive transient failures open a per-run provider circuit for 30 seconds and stop that run. Retry, circuit and token-usage events are streamed and persisted. Invalid credentials and malformed JSON fail without repeated billing attempts. Token counts come from provider usage metadata; zero-key mode correctly reports zero tokens.

Keys entered in the browser live only in tab memory, are not stored in local/session storage, and are excluded from SQLite. Provider config lives only in its active run task. Code and CI logs are intentionally journaled, so do not paste real secrets. BYOK sends code and diagnostic evidence to the provider you select. Endpoint validation rejects credentials in URLs, redirects, non-HTTPS public endpoints, and hosts resolving to private addresses. Private/local gateways require explicit `SENTINELFLOW_ALLOW_PRIVATE_LLM=1` on a trusted deployment. Use network egress controls to address DNS rebinding in shared deployments.

## Verification

Run both required checks from the workspace root:

```powershell
python start.py --skip-install --check
```

Or run them independently:

```powershell
.\.venv\Scripts\python -m pytest -c backend/pytest.ini backend/tests -q -W error
```

```powershell
npm --prefix frontend run build
```

Linux/macOS use `.venv/bin/python` for the backend command. The test suite exercises all three real red-to-green incident flows, multi-attempt feedback, a custom repair, failure-budget exhaustion, policy violations, timeout, cancellation, environment isolation, API/auth, WebSocket replay, artifact download, metrics, recovery, provider JSON validation, retry/circuit behavior and credential persistence boundaries. See [VALIDATION.md](VALIDATION.md) for verification performed in this workspace.

The frontend lockfile is committed. `npm --prefix frontend audit` checks its dependency graph. Optional backend auditing: install `pip-audit` in `.venv` and run `python -m pip_audit -r backend/requirements.txt`.

## Development

Terminal 1, from the workspace root:

```powershell
.\.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8787
```

Terminal 2:

```powershell
npm --prefix frontend run dev
```

Open http://127.0.0.1:5173. Vite proxies `/api` and `/ws` to port 8787. A separately hosted frontend may set build-time `VITE_API_BASE_URL`; configure the exact frontend origin in `SENTINELFLOW_ORIGINS` too.

## Docker

```powershell
docker compose up --build
```

Open http://127.0.0.1:8080. The backend image includes Python and Node. Nginx serves static assets and proxies HTTP/WebSocket traffic. The backend runs as a non-root user with a read-only root filesystem, a bounded temporary filesystem, dropped capabilities, process/memory/CPU limits and a persistent named SQLite volume. Only loopback port 8080 is published. Docker Engine is required. Stop with `docker compose down`; the named history volume is preserved.

## API surface

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Liveness, version, active runs, authentication requirement |
| GET | `/api/scenarios`, `/api/dag`, `/api/config` | Bundled source/tests, graph definition and non-secret provider defaults |
| POST | `/api/runs` | Start a scenario or custom source/test incident; returns 202 |
| GET | `/api/runs?limit=50&offset=0` | Paginated durable history |
| GET | `/api/runs/{id}` | Source, cumulative diff, status and structured evidence |
| GET | `/api/runs/{id}/events?after=0&limit=1000` | Ordered event journal; paginate using last sequence |
| WS | `/ws/runs/{id}?after=0` | Replay missing events, then stream live events |
| POST | `/api/runs/{id}/cancel` | Cancel an active run |
| GET | `/api/runs/{id}/patch` | Download unified diff; `X-Patch-Verified` indicates acceptance |
| GET | `/api/metrics` | Pass rate, mean feedback loops, nearest-rank P95 latency, tokens |

Example request body: `{"scenario_id":"sql-auth","mode":"deterministic"}`. Custom fields: `title`, `code`, `tests`, `logs`, `language: "python"`. An optional `provider` contains `base_url`, `model`, `api_key` for BYOK. Events share `{run_id, seq, type, timestamp, data}`. The WebSocket closes normally after the final journal event. REST catch-up also lets the frontend recover through proxies without WebSocket support.

`SENTINELFLOW_API_TOKEN` enables constant-time bearer authentication for every incident/history endpoint. WebSockets authenticate with the first JSON message `{"token":"..."}` within five seconds, keeping tokens out of URLs. Browser origins are checked. HTTP requests are capped at 100 KB; source, tests and logs have individual limits; four runs may execute at once. Excess run concurrency returns HTTP 429 with `Retry-After`.

Metrics use all terminal outcomes, including errors/cancellations/interruption, as the denominator. Mean repair loops is `max(attempts - 1, 0)` averaged over those outcomes. P95 uses nearest rank on recorded end-to-end durations. No synthetic reliability numbers are shown before runs exist.

## Deployment boundaries

Use **one Uvicorn worker**. Run ownership and cancellation are process-local; SQLite journaling does not turn this into a distributed worker queue. There is no automatic source repository write, deployment, git commit or merge. A downloaded candidate artifact may be unverified; inspect its run status/header before applying it.

Verification provides separate processes, clean temporary workspaces, a stripped environment, disabled third-party pytest plugin autoload, syntax checks, source allowlists, audit hooks, output/time budgets, and Linux CPU/address-space/file limits. Python asyncio on Windows receives a narrow exception for the standard-library socketpair needed by its event loop. These controls **are not a hostile-code VM or container-per-run security boundary**. The API, its database and the verifier currently share a service account/container. AST/pattern filtering cannot prove adversarial code safe. Run locally with trusted inputs; a public multi-tenant deployment needs disposable per-run OS/VM isolation, network egress denial, authentication, TLS, external rate limiting, encrypted retention and deletion policies. Containerization of the whole service is defense in depth, not equivalent to per-run isolation.

The SQL, JS and secret fixtures are intentionally vulnerable examples with dummy credentials. Independent tests prove those specific regressions; they do not establish general functional correctness or comprehensive security.

## Layout

```text
backend/
  main.py                 REST, WebSocket, auth, static serving, lifecycle
  config.py, models.py    Settings and validated contracts
  storage.py              SQLite runs + ordered journal + metrics
  scenarios.py            Real vulnerable fixtures and immutable tests
  engine/
    graph.py              Enforced DAG dependencies
    orchestrator.py       Agent transitions and bounded feedback
    agents.py             Triage, Auditor, Patch, Verifier
    sandbox.py            Policy, subprocesses, live pytest evidence
    llm.py                OpenAI-compatible BYOK + retry/circuit
  tests/                  Backend tests, including real subprocess flows
frontend/
  src/                    Mission Control, graph, inspector, diff, terminal
  Dockerfile, nginx.conf  Static production image + API/WS reverse proxy
Dockerfile                Backend production image
docker-compose.yml        Local container deployment
start.py                  Single-command setup/build/launch/check
DEMO_SCRIPT.md            Three-minute walkthrough
VALIDATION.md             Local validation evidence and limitations
LICENSE                   MIT
```
