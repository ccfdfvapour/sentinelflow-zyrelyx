# Local validation record

Verified on **2026-12-02**, Windows, Python **3.10.9**, Node.js **24.20.0**, npm **11.19.0**. All application source, its virtual environment, frontend dependencies, build output, database and browser evidence are in this workspace.

## Required checks

| Check | Result |
| --- | --- |
| Backend pytest, with warnings treated as errors | **44 passed**, no warnings |
| Frontend `npm run build` | **PASS** · TypeScript + Vite production build |
| Frontend `npm run format:check` | **PASS** |
| `pip check` | **No broken requirements** |
| `npm audit --audit-level=low` | **0 vulnerabilities reported** |
| `pip-audit -r backend/requirements.txt` | **No known vulnerabilities reported**, including resolved dependencies |

Production JS output is approximately **240 KB / 74 KB gzip**, with approximately **33 KB / 9 KB gzip** CSS. Sizes vary slightly with formatting/tool versions. Dependency audit results reflect the vulnerability databases at verification time.

## Real browser exercise

Microsoft Edge was controlled through Playwright CLI against the actual built frontend and FastAPI backend on `http://127.0.0.1:8787`. No API responses or terminal output were mocked in these browser runs.

| Operation | Observed result |
| --- | --- |
| Launch authentication incident | Original: 2 failed / 2 passed; candidate: **4 passed**, one attempt |
| Launch reservation incident | Original failures; first candidate rejected; second candidate: **4 passed**, two attempts and one feedback loop |
| Launch JavaScript secret/validation incident | Actual Node subprocess calls; candidate: **7 passed**, one attempt |
| Launch custom Python range regression | Original: 2 failed; candidate: **2 passed**, one attempt |
| Click Auditor agent | Structured CWE-89 finding with line 11 and source evidence |
| History → replay reservation | Persisted events animate with `REPLAYING`; no new execution |
| Download patch | Browser downloaded a real `.patch` containing the verified custom-code change |
| Mobile history navigation | Run journal opens at **390 × 844** |
| Mobile document width | `documentElement.scrollWidth === innerWidth === 390` |
| Model connection | BYOK fields/presets render; Escape dismisses the modal |
| Browser console | **0 errors, 0 warnings** |

Generated screenshots are under `output/playwright/`:

- `mission-control-desktop.png`
- `custom-repair-desktop.png`
- `mission-control-mobile.png`

These screenshots and the runtime database are ignored by Git; they remain available locally. The database contains **five genuine browser executions** at the time of this record: two authentication runs, one reservation run, one JavaScript run and one custom run. All five passed; reported mean feedback loops was **0.2**, P95 end-to-end latency **1703 ms**, and provider tokens **0**. These are small-sample demo measurements, not a production benchmark. Backend tests use separate disposable databases and do not inflate these UI metrics.

## Deployment validation limits

- The single-command launcher was exercised, and the built app is served by FastAPI on loopback port 8787. Port 8000 is reserved on this host.
- Docker Compose YAML was parsed and both service definitions were checked. **Docker Engine is not installed here**, so image builds, container health checks and Linux container runtime behavior were **not** smoke-tested.
- The OpenAI-compatible wire adapter is covered by tests for structured responses, token accounting, rate limits, timeouts, malformed output, circuit opening, endpoint policy and credential rejection. **No paid external-provider call was made** because no provider key was supplied.
- GitHub Actions is configured for Python 3.12 / Node 24 on Windows and Ubuntu. Those hosted jobs have not been run from this workspace.
- Subprocess separation and policy checks are verified locally. This does not establish hostile-code VM isolation; see the explicit deployment boundaries in [README.md](README.md).

## Reproduce

From the workspace root:

```powershell
python start.py --skip-install --check
```

For a strict backend check:

```powershell
.\.venv\Scripts\python -m pytest -c backend/pytest.ini backend/tests -q -W error
```

Formatting and auditing tools can be installed with `python -m pip install -r backend/requirements-dev.txt` inside the virtual environment. Python formatting/linting is scoped by `ruff.toml`; frontend formatting is available through `npm --prefix frontend run format:check`.
