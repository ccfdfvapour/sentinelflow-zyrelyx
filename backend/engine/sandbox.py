"""Disposable, bounded subprocess verification. Not a hostile-code VM boundary.

Source is policy-checked before execution, inherits no service credentials, and
is run with an isolated Python interpreter, plugin autoload disabled and a wall
clock/output budget. Deploy the API in the provided restricted container when
accepting code from other people. Never expose the local runner publicly.
"""

import ast
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from backend.models import Verification

Emit = Callable[[str, dict], Awaitable[None]]
MAX_OUTPUT = 60000
ALLOWED_IMPORTS = {
    "asyncio",
    "sqlite3",
    "fastapi",
    "math",
    "re",
    "json",
    "typing",
    "collections",
    "datetime",
    "decimal",
    "pytest",
    "app",
}
DENIED_NAMES = {
    "eval",
    "exec",
    "compile",
    "open",
    "input",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "breakpoint",
    "help",
    "type",
    "memoryview",
}
DENIED_ATTRIBUTES = {
    "read_text",
    "write_text",
    "read_bytes",
    "write_bytes",
    "read",
    "write",
    "unlink",
    "remove",
    "rmdir",
    "mkdir",
    "load_extension",
    "enable_load_extension",
    "backup",
    "iterdump",
    "executescript",
    "create_function",
    "create_aggregate",
    "create_window_function",
}


class SandboxPolicyError(ValueError):
    pass


def validate_source(code: str, language: str = "python"):
    if language == "javascript":
        forbidden = r"\b(require|import|process|global|globalThis|eval|Function|fetch|WebAssembly|constructor|prototype|__proto__)\b"
        if re.search(forbidden, code) or re.search(
            r"\\u[0-9a-fA-F]{4}|\\x[0-9a-fA-F]{2}", code
        ):
            raise SandboxPolicyError(
                "JavaScript policy: imports, runtime access and dynamic execution are disabled"
            )
        return
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = (
                [a.name.split(".")[0] for a in node.names]
                if isinstance(node, ast.Import)
                else [(node.module or "").split(".")[0]]
            )
            if any(n not in ALLOWED_IMPORTS for n in names) or (
                isinstance(node, ast.ImportFrom) and node.level
            ):
                raise SandboxPolicyError(
                    "Python policy: import outside the verification allowlist"
                )
        if isinstance(node, ast.Name) and (
            node.id in DENIED_NAMES or node.id.startswith("__")
        ):
            raise SandboxPolicyError(f"Python policy: {node.id} is disabled")
        if isinstance(node, ast.Attribute) and (
            node.attr.startswith("_") or node.attr in DENIED_ATTRIBUTES
        ):
            raise SandboxPolicyError(
                f"Python policy: attribute {node.attr} is disabled"
            )
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "connect"
        ):
            if (
                not node.args
                or not isinstance(node.args[0], ast.Constant)
                or node.args[0].value != ":memory:"
            ):
                raise SandboxPolicyError(
                    "SQLite verification supports in-memory databases only"
                )
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and (
                "__" in node.value
                or "load_extension" in node.value
                or re.search(r"\bATTACH\b", node.value, re.I)
            )
        ):
            raise SandboxPolicyError(
                "Python policy: dynamic introspection or external SQLite access is disabled"
            )


RUNNER = """
import os, sys, socket, json
from pathlib import Path
root = Path.cwd().resolve()
allow_node = %s
if sys.platform != "win32":
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    resource.setrlimit(resource.RLIMIT_FSIZE, (8388608, 8388608))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    # V8 reserves a large virtual address cage even for a small heap. Its real
    # memory is bounded by --max-old-space-size and the deployment cgroup.
    if not allow_node:
        resource.setrlimit(resource.RLIMIT_AS, (1073741824, 1073741824))
import pytest
sys.path.insert(0, str(root))
def guard(event, args):
    # Python's Windows socketpair is implemented with two loopback sockets.
    # Allow only that exact stdlib code object, never general loopback traffic.
    if event in ("socket.connect", "socket.bind") and sys.platform == "win32" and sys._getframe(1).f_code is socket.socketpair.__code__:
        return
    if event in ("socket.connect", "socket.bind", "os.system", "os.fork", "os.posix_spawn"):
        raise PermissionError("Sandbox: network and shell access disabled")
    if event == "subprocess.Popen" and not allow_node:
        raise PermissionError("Sandbox: nested subprocess disabled")
    if event == "open" and isinstance(args[0], (str, bytes)):
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
        if writing and os.fsdecode(path).lower() != os.devnull.lower() and not Path(os.fsdecode(path)).resolve().is_relative_to(root):
            raise PermissionError("Sandbox: write outside temporary workspace disabled")
sys.addaudithook(guard)
class Evidence:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.failed or report.skipped:
            if report.outcome in self.counts:
                self.counts[report.outcome] += 1
evidence = Evidence()
exit_code = pytest.main(["-v", "--tb=short", "--color=no", "--log-file=sandbox.log", "-p", "no:cacheprovider", "test_incident.py"], plugins=[evidence])
Path("evidence.json").write_text(json.dumps(evidence.counts), encoding="utf-8")
raise SystemExit(exit_code)
"""


class Sandbox:
    def __init__(self, timeout: float = 20):
        self.timeout = timeout

    async def verify(
        self,
        code: str,
        tests: str,
        language: str,
        phase: str,
        emit: Emit,
        trusted_tests: bool = False,
    ) -> Verification:
        started = time.monotonic()
        try:
            validate_source(code, language)
            if not trusted_tests:
                validate_source(tests)
        except (SandboxPolicyError, SyntaxError) as exc:
            output = f"{type(exc).__name__}: {exc}"
            await emit(
                "terminal", {"phase": phase, "stream": "stderr", "text": output + "\n"}
            )
            return Verification(
                passed=False, exit_code=2, output=output, duration_ms=0, phase=phase
            )
        with tempfile.TemporaryDirectory(prefix="sentinelflow-") as directory:
            root = Path(directory)
            filename = "app.py" if language == "python" else "app.js"
            (root / filename).write_text(code, encoding="utf-8")
            (root / "test_incident.py").write_text(tests, encoding="utf-8")
            (root / "runner.py").write_text(
                RUNNER
                % ("True" if trusted_tests and language == "javascript" else "False"),
                encoding="utf-8",
            )
            environment = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "LD_LIBRARY_PATH"}
            }
            environment.update(
                {
                    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                    "PYTHONIOENCODING": "utf-8",
                    "HOME": directory,
                    "TMP": directory,
                    "TEMP": directory,
                    "TMPDIR": directory,
                    "NO_COLOR": "1",
                }
            )
            commands = (
                [[sys.executable, "-I", "-m", "py_compile", filename]]
                if language == "python"
                else [[shutil.which("node") or "node", "--check", filename]]
            )
            commands.append([sys.executable, "-I", "-u", "runner.py"])
            output = ""
            exit_code = 0
            timed_out = False
            for command in commands:
                await emit(
                    "terminal",
                    {
                        "phase": phase,
                        "stream": "system",
                        "text": "$ "
                        + " ".join([Path(command[0]).name, *command[1:]])
                        + "\n",
                    },
                )
                try:
                    process = await asyncio.create_subprocess_exec(
                        *command,
                        cwd=root,
                        env=environment,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                        start_new_session=os.name != "nt",
                    )
                except OSError as exc:
                    message = f"Runtime unavailable: {exc.strerror or type(exc).__name__}. Install Python dependencies and Node.js.\n"
                    await emit(
                        "terminal",
                        {"phase": phase, "stream": "stderr", "text": message},
                    )
                    output += message
                    exit_code = 127
                    break

                async def drain():
                    nonlocal output
                    while True:
                        chunk = await process.stdout.read(2048)
                        if not chunk:
                            break
                        text = chunk.decode("utf-8", errors="replace")
                        remaining = MAX_OUTPUT - len(output)
                        output += text[: max(0, remaining)]
                        if remaining > 0:
                            await emit(
                                "terminal",
                                {
                                    "phase": phase,
                                    "stream": "stdout",
                                    "text": text[:remaining],
                                },
                            )
                        if len(output) >= MAX_OUTPUT:
                            raise SandboxPolicyError("Sandbox output budget exceeded")
                    return await process.wait()

                try:
                    remaining_time = max(
                        0.05, self.timeout - (time.monotonic() - started)
                    )
                    exit_code = await asyncio.wait_for(drain(), timeout=remaining_time)
                except (asyncio.TimeoutError, SandboxPolicyError) as exc:
                    timed_out = isinstance(exc, asyncio.TimeoutError)
                    exit_code = 124 if timed_out else 125
                    message = (
                        "\nSandbox timed out; process terminated.\n"
                        if timed_out
                        else "\nSandbox output budget exceeded; process terminated.\n"
                    )
                    output = output[:MAX_OUTPUT] + message
                    await emit(
                        "terminal",
                        {"phase": phase, "stream": "stderr", "text": message},
                    )
                finally:
                    if process.returncode is None:
                        if os.name == "nt":
                            # Reap the trusted Node test harness's descendants
                            # too, including a Node call stuck in user code.
                            try:
                                await asyncio.to_thread(
                                    subprocess.run,
                                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                    creationflags=subprocess.CREATE_NO_WINDOW,
                                    timeout=5,
                                    check=False,
                                )
                            except (OSError, subprocess.TimeoutExpired):
                                pass  # Direct process termination is the fallback below.
                        else:
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                        if process.returncode is None:
                            try:
                                process.kill()
                            except ProcessLookupError:
                                pass
                    await process.wait()
                if exit_code != 0:
                    break
            duration = int((time.monotonic() - started) * 1000)
            counts = {"passed": 0, "failed": 0, "skipped": 0}
            evidence_path = root / "evidence.json"
            if evidence_path.exists():
                counts.update(json.loads(evidence_path.read_text(encoding="utf-8")))
            accepted = (
                exit_code == 0
                and counts["passed"] > 0
                and counts["failed"] == 0
                and counts["skipped"] == 0
            )
            if exit_code == 0 and not accepted:
                exit_code = 5
                message = "Verification rejected: at least one passing test and no skipped tests are required.\n"
                output += message
                await emit(
                    "terminal", {"phase": phase, "stream": "stderr", "text": message}
                )
            return Verification(
                passed=accepted,
                exit_code=exit_code,
                output=output,
                duration_ms=duration,
                phase=phase,
                timed_out=timed_out,
                tests_passed=counts["passed"],
                tests_failed=counts["failed"],
                tests_skipped=counts["skipped"],
            )
