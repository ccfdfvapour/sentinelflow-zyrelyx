# SentinelFlow: three-minute technical demonstration

## Before recording

Run `python start.py`, then open **http://127.0.0.1:8787**. Leave the engine on **Zero-key**. No API key or network call is needed. Use a desktop browser at approximately 1440 × 1000. The application intentionally has no fabricated history or prefilled reliability metrics; any existing history is from actual executions.

## 0:00–0:25 · Explain the acceptance gate

“SentinelFlow turns a failing build into a patch backed by executable evidence. Four specialized agents handle triage, security auditing, patch generation and independent verification. The verifier controls success. This demo uses no language-model key, but every failure and every passing test is real.”

Point to the four DAG nodes, three incident cards and sandbox terminal. Explain that metrics derive from saved run outcomes.

## 0:25–1:05 · Exploit and repair a real route

Click **Authentication bypass** once. Watch the terminal reproduce failed tests against the vulnerable FastAPI route. Inspect **Auditor** to show the structured CWE-89 finding and source line.

“The route interpolates a username into SQL. `admin' --` bypasses the password check. Patch binds both credentials as SQLite parameters. Verifier compiles the candidate and reruns the unchanged tests in a fresh subprocess.”

Point to the side-by-side diff and the **4 passed** terminal summary. Click **Download patch** to demonstrate the real unified diff artifact.

## 1:05–1:45 · Let verification reject a plausible fix

Click **Reservation race condition**. The original run fails because a cooperative yield causes a lost update. The first conservative patch removes that yield.

“The first candidate repairs the race, but independent tests still reject the capacity boundary. SentinelFlow routes the actual failing pytest output back to Patch, applies the strict capacity guard, and verifies a second candidate. The retry count and journal show this is a feedback loop, not a scripted success animation.”

Point to attempt 2, the feedback edge, the `repair_loop` entry, and the final **4 passed**. Inspect **Verifier** JSON for exit code and test evidence.

## 1:45–2:10 · Cross-language security repair

Click **Leaked secret & unsafe input**.

“This incident is JavaScript. Pytest invokes actual Node.js against a checkout module. The repair removes a dummy embedded credential and its response field, then validates integer quantities, numeric prices and finiteness. Seven independent regression tests must pass.”

Show the removed `apiKey` field and validation guard in the diff. The key is deliberately fake.

## 2:10–2:35 · Durable evidence and custom source

Open **Run history**, then replay the reservation incident. The stream animates saved SQLite sequence-numbered events without executing code again.

“Every agent decision, candidate diff and sandbox result is replayable. Pass rate, mean feedback loops and P95 latency come from those terminal outcomes.”

Open **Custom incident** to show the editable source, independent pytest tests and log input. The prefilled Python range-boundary example is executable in zero-key mode. Close it if time is short, or launch it for an additional live repair.

## 2:35–3:00 · Model integration and honest boundaries

Open **Model connection**, select **Bring your key**, and show presets/custom gateway fields without entering a real key on camera.

“The same acceptance gate supports OpenAI-compatible providers. Patch output is schema-validated; timeout and rate-limit retries emit live events, and repeated failures open a circuit. Keys remain in memory. The zero-key engine supports explicit repair patterns; arbitrary fixes need a model and remain subject to sandbox policy.”

“The local verifier uses isolated processes and bounded temporary workspaces. Public hostile-code execution needs stronger per-run OS isolation. SentinelFlow exports reviewed patches; it does not silently deploy them.”

Finish on the verified Mission Control run. Mention `python start.py --skip-install --check` for tests plus production build, Docker Compose for local deployment, and the MIT license.

## If something fails live

- A missing Node runtime is reported as a real sandbox infrastructure error; install Node and rerun, or use the backend image.
- A custom pattern outside zero-key coverage fails explicitly. Switch to BYOK or use the supplied custom example.
- A provider error is visible in the feed. Switch to Zero-key and launch a bundled incident to continue without external availability.
- A disconnected stream catches up from the durable journal. Use Run history to reopen the run.
- A port bind error is resolved with `python start.py --skip-install --port 8788`; open the printed URL.
