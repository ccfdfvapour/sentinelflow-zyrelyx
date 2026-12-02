# Competition: Zyrelyx Global AI Hackathon ($15,000 Prize Pool, URGENT Deadline: Dec 7, 2026)
URL: https://zyrelyx-global-ai-hackathon.devpost.com/
Judging Criteria: End-to-End Execution (live working build + clean source code), Thoughtful Model & Tool Integration (structured outputs, tool calling, failure/rate-limit/edge-case handling), Practical Value, Clear Technical Communication.

## Product Blueprint: SentinelFlow — Self-Healing Multi-Agent CI/CD & Code Security Orchestrator
Build a complete, genuinely working, production-grade full-stack application:

1. **Backend (`backend/` — Python FastAPI + WebSocket + SQLite)**:
   - **Real Multi-Agent DAG Orchestration Engine (`engine/orchestrator.py`)** with 4 specialized agents:
     1. `TriageAgent`: Parses failing CI logs / pytest tracebacks / security scan alerts / raw code snippets into structured incident schemas (Pydantic).
     2. `AuditorAgent`: Performs real static AST & security pattern analysis (SQLi, command injection, secret leaks, race/edge bugs) + root-cause localization.
     3. `PatchAgent`: Synthesizes minimal unified diffs (`diff -u`) with structured rationale, risk score, and retry/circuit-breaker handling for LLM timeouts/rate limits.
     4. `VerifierAgent`: Runs an **ACTUAL isolated subprocess verification** (syntax compile + pytest / assertion check against the patched file in a temp sandbox!) and feeds failing stderr back to `PatchAgent` for up to 3 self-healing repair loops!
   - **Dual LLM Mode**: Real OpenAI-compatible API adapter (supports OpenAI / Gemini / Agnes / OpenRouter via env vars or UI BYOK) **AND** a rock-solid **Zero-Key Live Deterministic Engine** that actually analyzes & repairs real bundled buggy Python/JS codebases end-to-end (including real pytest failure -> real unified diff -> real pytest PASS!) so judges can test live with zero API keys!
   - **REST + WebSocket API**: Real-time streaming of DAG node states, token/latency metrics, circuit-breaker retries, replayable SQLite run history, and downloadable patch artifacts.

2. **Frontend (`frontend/` — Modern React + TypeScript + Vite + Tailwind CSS)**:
   - Sleek dark/engineering-grade Mission Control UI:
     - **Interactive Live Agent DAG Graph** (shows Triage -> Auditor -> Patch -> Verifier loop pulsing in real time with latency, retry count, and structured JSON inspection).
     - **3 One-Click Real Incident Scenarios** (1: SQL Injection + Auth Bypass in Flask/FastAPI route; 2: Async Race/Off-by-one Bug breaking unit tests; 3: Hardcoded Secret + Broken Input Validation) PLUS custom code/log paste!
     - **Side-by-Side Diff Viewer + Live Sandbox Pytest Terminal Output** (showing RED failed tests turning GREEN after self-healing!).
     - **Run Replay History & Reliability Metrics Panel** (pass rate, mean repair loops, p95 latency).

3. **Deployment, Tests & Submission Kit**:
   - `pytest` backend test suite + frontend build check (`npm run build`) — ALL MUST PASS!
   - `Dockerfile` + `docker-compose.yml` + single-command local launcher (`start.py` / `README.md`) + `DEMO_SCRIPT.md` (3-min technical walkthrough) + MIT `LICENSE`.
