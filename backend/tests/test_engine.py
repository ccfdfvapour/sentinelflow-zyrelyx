import asyncio
import json

import pytest

from backend.config import Settings
from backend.engine.agents import AuditorAgent, PatchAgent, TriageAgent
from backend.engine.orchestrator import RunManager
from backend.engine.sandbox import Sandbox, SandboxPolicyError, validate_source
from backend.models import RunRequest
from backend.scenarios import SCENARIOS
from backend.storage import Store


@pytest.mark.parametrize(
    "scenario_id,expected_attempts",
    [("sql-auth", 1), ("async-race", 2), ("secret-validation", 1)],
)
async def test_real_end_to_end_red_to_green(tmp_path, scenario_id, expected_attempts):
    scenario = SCENARIOS[scenario_id]
    store = Store(tmp_path / "runs.sqlite3")
    manager = RunManager(store, Settings(database=store.path))
    request = RunRequest(
        scenario_id=scenario.id,
        code=scenario.code,
        tests=scenario.tests,
        logs=scenario.logs,
        title=scenario.title,
        language=scenario.language,
    )
    run_id = manager.start(request)
    await manager.tasks[run_id]
    run = store.get(run_id)
    assert run["status"] == "passed", json.dumps(run["result"], indent=2) + str(
        run["error"]
    )
    assert run["attempts"] == expected_attempts
    assert run["result"]["baseline"]["passed"] is False
    assert "failed" in run["result"]["baseline"]["output"]
    assert "passed" in run["result"]["verification"]["output"]
    assert run["result"]["verification"]["exit_code"] == 0
    assert run["tests"] == scenario.tests
    assert run["diff"].startswith("--- a/app.")
    assert run["patched_code"] != scenario.code
    assert run["tokens"] == 0
    events = store.events(run_id)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["type"] == "run_finished"
    assert (
        len([e for e in events if e["type"] == "repair_loop"]) == expected_attempts - 1
    )
    assert {e["data"]["node"] for e in events if e["type"] == "node"} == {
        "triage",
        "auditor",
        "patch",
        "verifier",
    }
    assert store.metrics()["pass_rate"] == 1


async def test_custom_python_range_repair(tmp_path):
    store = Store(tmp_path / "runs.sqlite3")
    manager = RunManager(store, Settings(database=store.path))
    request = RunRequest(
        code="def collect(items):\n    return [items[i] for i in range(len(items) + 1)]\n",
        tests="from app import collect\ndef test_collect():\n    assert collect([1,2]) == [1,2]\ndef test_empty():\n    assert collect([]) == []\n",
    )
    run_id = manager.start(request)
    await manager.tasks[run_id]
    assert store.get(run_id)["status"] == "passed", store.get(run_id)


async def test_budget_exhaustion_cannot_report_success(tmp_path, monkeypatch):
    from backend.models import PatchProposal

    async def unchanged(self, code, *args):
        return PatchProposal(
            code=code, rationale="Rejected unchanged candidate", risk_score=0.9
        )

    monkeypatch.setattr(PatchAgent, "run", unchanged)
    store = Store(tmp_path / "runs.sqlite3")
    manager = RunManager(store, Settings(database=store.path))
    request = RunRequest(
        code="def f():\n    return 1\n",
        tests="from app import f\ndef test_f():\n    assert f() == 2\n",
    )
    run_id = manager.start(request)
    await manager.tasks[run_id]
    run = store.get(run_id)
    assert run["status"] == "failed"
    assert run["attempts"] == 3
    assert len([e for e in store.events(run_id) if e["type"] == "repair_loop"]) == 2


async def test_unsupported_deterministic_source_explains_failure(tmp_path):
    store = Store(tmp_path / "runs.sqlite3")
    manager = RunManager(store, Settings(database=store.path))
    run_id = manager.start(
        RunRequest(
            code="def f():\n    return 1\n",
            tests="from app import f\ndef test_f():\n    assert f() == 2\n",
        )
    )
    await manager.tasks[run_id]
    assert store.get(run_id)["status"] == "error"
    assert "BYOK" in store.get(run_id)["error"]


async def test_cancellation_reaps_process_and_records_terminal_event(tmp_path):
    store = Store(tmp_path / "runs.sqlite3")
    manager = RunManager(store, Settings(database=store.path))
    request = RunRequest(
        code="def f():\n    while True:\n        pass\n",
        tests="from app import f\ndef test_f():\n    f()\n",
    )
    run_id = manager.start(request)
    await asyncio.sleep(0.15)
    assert await manager.cancel(run_id)
    assert store.get(run_id)["status"] == "cancelled"
    assert store.events(run_id)[-1]["type"] == "run_finished"


async def test_sandbox_timeout_and_live_output():
    events = []

    async def emit(kind, data):
        events.append((kind, data))

    result = await Sandbox(timeout=0.5).verify(
        "def f():\n    while True:\n        pass\n",
        "from app import f\ndef test_f():\n    f()\n",
        "python",
        "test",
        emit,
    )
    assert result.timed_out
    assert result.exit_code == 124
    assert result.passed is False
    assert events


async def test_sandbox_never_inherits_service_secrets(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "never-leak-me")

    async def emit(*args):
        pass

    # Trusted harness can inspect the environment; submitted code cannot import os.
    result = await Sandbox().verify(
        "x = 1\n",
        "import os\ndef test_sanitized():\n    assert 'LLM_API_KEY' not in os.environ\n",
        "python",
        "test",
        emit,
        trusted_tests=True,
    )
    assert result.passed, result.output


async def test_skipped_tests_cannot_be_used_as_verification():
    async def emit(*args):
        pass

    result = await Sandbox().verify(
        "x = 1\n",
        "import pytest\n@pytest.mark.skip(reason='not evidence')\ndef test_skip():\n    assert False\n",
        "python",
        "test",
        emit,
    )
    assert not result.passed
    assert result.exit_code == 5
    assert result.tests_skipped == 1


@pytest.mark.parametrize(
    "code",
    [
        "import os\nos.system('whoami')",
        "open('secret')",
        "import socket",
        "getattr(1, 'real')",
        "x.__class__",
        "import sqlite3\nconn = sqlite3.connect('/etc/passwd')",
        "import sqlite3\nx = 'ATTACH DATABASE evil'",
        "x = '__builtins__'",
    ],
)
def test_execution_policy_blocks_unsafe_python(code):
    with pytest.raises(SandboxPolicyError):
        validate_source(code)


@pytest.mark.parametrize(
    "code",
    ["require('fs')", "process.env", "x.constructor('x')", "globalThis.fetch('x')"],
)
def test_execution_policy_blocks_unsafe_javascript(code):
    with pytest.raises(SandboxPolicyError):
        validate_source(code, "javascript")


def test_security_auditor_localizes_dangerous_sinks():
    findings = (
        AuditorAgent()
        .run(
            "import os\nos.system(user_input)\nAPI_KEY = 'this-is-a-secret'\n", "python"
        )
        .findings
    )
    assert {f.rule for f in findings} == {"CWE-78", "CWE-798"}
    assert {f.line for f in findings} == {2, 3}


def test_triage_structures_real_traceback():
    incident = TriageAgent().run(
        "CI failure",
        "def f(): pass",
        "FAILED test_f: IndexError at app.py:12",
        "python",
    )
    assert incident.exception == "IndexError"
    assert incident.failing_tests == ["test_f"]
    assert incident.affected_lines == [12]


def test_restart_recovers_incomplete_runs(tmp_path):
    store = Store(tmp_path / "runs.sqlite3")
    store.create("interrupted", RunRequest(scenario_id="sql-auth"))
    store.recover()
    assert store.get("interrupted")["status"] == "interrupted"
    assert store.events("interrupted")[-1]["data"]["status"] == "interrupted"


async def test_active_capacity_is_bounded(tmp_path):
    store = Store(tmp_path / "runs.sqlite3")
    manager = RunManager(store, Settings(database=store.path, max_active_runs=1))
    manager.start(RunRequest(scenario_id="sql-auth"))
    with pytest.raises(RuntimeError, match="capacity"):
        manager.start(RunRequest(scenario_id="sql-auth"))
    await manager.shutdown()
