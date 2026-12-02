"""Explicit four-node DAG. Only the verifier may authorize a successful run."""

import asyncio
import time
import uuid

from backend.config import Settings
from backend.engine.agents import AuditorAgent, PatchAgent, TriageAgent, VerifierAgent
from backend.engine.graph import ExecutionGraph
from backend.engine.llm import OpenAIAdapter
from backend.engine.sandbox import Sandbox
from backend.models import ProviderConfig, RunRequest
from backend.storage import Store

DAG = {
    "nodes": ["triage", "auditor", "patch", "verifier"],
    "edges": [["triage", "auditor"], ["auditor", "patch"], ["patch", "verifier"]],
    "feedback": ["verifier", "patch"],
    "max_attempts": 3,
}


class RunManager:
    def __init__(self, store: Store, settings: Settings):
        self.store = store
        self.settings = settings
        self.tasks: dict[str, asyncio.Task] = {}

    def start(self, request: RunRequest) -> str:
        if len(self.tasks) >= self.settings.max_active_runs:
            raise RuntimeError(
                "Run capacity reached; wait for an active sandbox to finish"
            )
        run_id = uuid.uuid4().hex
        self.store.create(run_id, request)
        task = asyncio.create_task(
            self.execute(run_id, request), name=f"repair-{run_id}"
        )
        self.tasks[run_id] = task
        task.add_done_callback(lambda _: self.tasks.pop(run_id, None))
        return run_id

    async def shutdown(self):
        await asyncio.gather(
            *(self.cancel(run_id) for run_id in list(self.tasks)),
            return_exceptions=True,
        )

    async def cancel(self, run_id):
        task = self.tasks.get(run_id)
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            # Cancellation before the task's first instruction cannot enter its
            # try/finally. Make that case durable here as well.
            if self.store.get(run_id)["status"] in {"queued", "running"}:
                self.store.update(
                    run_id, status="cancelled", error="Cancelled by operator"
                )
                self.store.event(run_id, "run_finished", {"status": "cancelled"})
            return True
        return False

    async def execute(self, run_id, request: RunRequest):
        started = time.monotonic()
        adapter = None
        active_node = None
        attempts = 0
        result = {}
        graph = ExecutionGraph(DAG)

        async def emit(kind, data):
            self.store.event(run_id, kind, data)
            await asyncio.sleep(0)

        async def node(name, state, data=None, duration_ms=0, attempt=0):
            nonlocal active_node
            if state == "running":
                graph.enter(name)
            else:
                graph.finish(name, state == "passed")
            active_node = name if state == "running" else None
            await emit(
                "node",
                {
                    "node": name,
                    "state": state,
                    "duration_ms": duration_ms,
                    "attempt": attempt,
                    "output": data or {},
                },
            )

        try:
            self.store.update(run_id, status="running")
            await emit("run_started", {"mode": request.mode, "dag": DAG})
            if request.mode == "byok":
                config = request.provider or ProviderConfig(
                    base_url=self.settings.llm_base_url,
                    model=self.settings.llm_model,
                    api_key=self.settings.llm_api_key,
                )
                if not config.api_key.get_secret_value() and self.settings.llm_api_key:
                    config = config.model_copy(
                        update={
                            "api_key": ProviderConfig(
                                api_key=self.settings.llm_api_key
                            ).api_key
                        }
                    )
                adapter = OpenAIAdapter(config, emit, self.settings.allow_private_llm)
            triage, auditor = TriageAgent(), AuditorAgent()
            patcher = PatchAgent(adapter)
            verifier = VerifierAgent(Sandbox(self.settings.sandbox_timeout))
            await emit(
                "baseline_started",
                {
                    "message": "Reproducing original source with unchanged regression tests"
                },
            )
            baseline = await verifier.run(
                request.code,
                request.tests,
                request.language,
                "baseline",
                emit,
                bool(request.scenario_id),
            )
            result["baseline"] = baseline.model_dump()
            await emit("verification", baseline.model_dump())
            self.store.update(run_id, result=result)
            t = time.monotonic()
            await node("triage", "running")
            incident = triage.run(
                request.title,
                request.code,
                request.logs + "\n" + baseline.output,
                request.language,
            )
            result["incident"] = incident.model_dump()
            await node(
                "triage",
                "passed",
                incident.model_dump(),
                int((time.monotonic() - t) * 1000),
            )
            t = time.monotonic()
            await node("auditor", "running")
            audit = auditor.run(request.code, request.language)
            result["audit"] = audit.model_dump()
            await node(
                "auditor",
                "passed",
                audit.model_dump(),
                int((time.monotonic() - t) * 1000),
            )
            if (
                baseline.exit_code in {3, 4, 5, 124, 125, 127}
                or "SandboxPolicyError" in baseline.output
            ):
                raise ValueError(
                    "Baseline could not execute safely. Review sandbox output before repairing."
                )
            if baseline.passed and not audit.findings:
                raise ValueError(
                    "No failing regression or static finding was reproduced; supply tests that expose the incident"
                )
            current = request.code
            feedback = baseline.output
            for attempt in range(1, self.settings.max_attempts + 1):
                attempts = attempt
                self.store.update(run_id, attempts=attempt)
                t = time.monotonic()
                await node("patch", "running", attempt=attempt)
                proposal = await patcher.run(current, request.language, audit, feedback)
                filename = "app.py" if request.language == "python" else "app.js"
                diff = patcher.diff(request.code, proposal.code, filename)
                self.store.update(run_id, patched_code=proposal.code, diff=diff)
                await emit(
                    "patch",
                    {
                        "attempt": attempt,
                        "code": proposal.code,
                        "diff": diff,
                        "rationale": proposal.rationale,
                        "risk_score": proposal.risk_score,
                    },
                )
                await node(
                    "patch",
                    "passed",
                    {
                        "rationale": proposal.rationale,
                        "risk_score": proposal.risk_score,
                        "diff": diff,
                    },
                    int((time.monotonic() - t) * 1000),
                    attempt,
                )
                t = time.monotonic()
                await node("verifier", "running", attempt=attempt)
                verified = await verifier.run(
                    proposal.code,
                    request.tests,
                    request.language,
                    f"attempt-{attempt}",
                    emit,
                    bool(request.scenario_id),
                )
                residual = auditor.run(proposal.code, request.language)
                critical = [
                    finding.model_dump()
                    for finding in residual.findings
                    if finding.severity == "critical"
                ]
                accepted = verified.passed and not critical
                result.update(
                    {
                        "verification": verified.model_dump(),
                        "remaining_findings": [
                            f.model_dump() for f in residual.findings
                        ],
                        "proposal": {
                            "rationale": proposal.rationale,
                            "risk_score": proposal.risk_score,
                        },
                    }
                )
                self.store.update(
                    run_id, result=result, tokens=adapter.tokens if adapter else 0
                )
                await emit("verification", verified.model_dump())
                await node(
                    "verifier",
                    "passed" if accepted else "failed",
                    {**verified.model_dump(), "remaining_critical_findings": critical},
                    int((time.monotonic() - t) * 1000),
                    attempt,
                )
                if accepted:
                    self.store.update(run_id, status="passed")
                    break
                current = proposal.code
                feedback = verified.output + (
                    "\nRemaining critical security findings: " + str(critical)
                    if critical
                    else ""
                )
                audit = residual
                if attempt < self.settings.max_attempts:
                    graph.repair()
                    await emit(
                        "repair_loop",
                        {
                            "attempt": attempt,
                            "next_attempt": attempt + 1,
                            "feedback": feedback[-16000:],
                            "reason": "Independent verification rejected the candidate",
                        },
                    )
            else:
                self.store.update(
                    run_id,
                    status="failed",
                    error="Repair budget exhausted; no verified patch accepted",
                )
        except asyncio.CancelledError:
            self.store.update(
                run_id, status="cancelled", error="Cancelled by operator or shutdown"
            )
            if active_node:
                await node(
                    active_node, "failed", {"error": "Cancelled"}, attempt=attempts
                )
        except Exception as exc:
            # Never journal raw HTTP errors, request headers or provider secrets.
            message = (
                str(exc)[:1000]
                if isinstance(exc, (ValueError, RuntimeError))
                else f"Internal {type(exc).__name__}; see server logs"
            )
            if adapter:
                key = adapter.config.api_key.get_secret_value()
                if key:
                    message = message.replace(key, "[redacted]")
            self.store.update(run_id, status="error", error=message)
            if active_node:
                await node(active_node, "failed", {"error": message}, attempt=attempts)
            await emit("error", {"message": message})
        finally:
            duration = int((time.monotonic() - started) * 1000)
            self.store.update(
                run_id, duration_ms=duration, tokens=adapter.tokens if adapter else 0
            )
            final = self.store.get(run_id)
            await emit(
                "run_finished",
                {
                    "status": final["status"],
                    "attempts": attempts,
                    "duration_ms": duration,
                    "tokens": final["tokens"],
                    "error": final["error"],
                },
            )
