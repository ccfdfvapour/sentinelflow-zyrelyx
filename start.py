#!/usr/bin/env python3
"""One-command, workspace-local installation, production build and launch."""

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(args, cwd=ROOT):
    subprocess.run([str(arg) for arg in args], cwd=cwd, check=True)


def main():
    parser = argparse.ArgumentParser(
        description="Build and launch SentinelFlow locally"
    )
    parser.add_argument(
        "--skip-install",
        action="store_true",
        help="Reuse the installed workspace environment and frontend build",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run backend tests and frontend build, then exit",
    )
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Python 3.10+ is required")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or not shutil.which("node"):
        parser.error("Install Node.js 22+ (including npm), then rerun this command")
    environment = ROOT / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    if not args.skip_install:
        run([python, "-m", "pip", "install", "-r", ROOT / "backend/requirements.txt"])
        run([npm, "ci"], ROOT / "frontend")
        run([npm, "run", "build"], ROOT / "frontend")
    # python-dotenv is installed with the backend; load .env only for the app,
    # without installing packages into the caller's global Python environment.
    if (ROOT / ".env").is_file():
        env_reader = "import json; from dotenv import dotenv_values; print(json.dumps({k:v for k,v in dotenv_values('.env').items() if v is not None}))"
        import json

        values = json.loads(
            subprocess.check_output(
                [str(python), "-c", env_reader], cwd=ROOT, text=True
            )
        )
        for key, value in values.items():
            os.environ.setdefault(key, value)
    if args.check:
        run([python, "-m", "pytest", "-c", "backend/pytest.ini", "backend/tests", "-q"])
        if args.skip_install:
            run([npm, "run", "build"], ROOT / "frontend")
        return
    if not (ROOT / "frontend/dist/index.html").exists():
        parser.error("No frontend build found. Run without --skip-install first")
    # Keep WebSocket origin validation correct for an operator-selected port.
    origins = os.environ.get(
        "SENTINELFLOW_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080",
    )
    os.environ["SENTINELFLOW_ORIGINS"] = (
        origins + f",http://localhost:{args.port},http://127.0.0.1:{args.port}"
    )
    print(
        f"\nSentinelFlow Mission Control: http://127.0.0.1:{args.port}\nAPI reference: http://127.0.0.1:{args.port}/docs\nCtrl+C to stop.\n",
        flush=True,
    )
    try:
        run(
            [
                python,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(args.port),
                "--workers",
                "1",
                "--no-access-log",
            ]
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(
            f"Step failed with exit code {exc.returncode}. Fix the reported error and rerun.",
            file=sys.stderr,
        )
        sys.exit(exc.returncode)
