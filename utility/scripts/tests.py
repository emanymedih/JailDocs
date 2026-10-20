"""One cross-platform command for all checks applicable to stage 1.

Frontend checks are mandatory; pass ``--skip-frontend`` to run backend checks only.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = {**os.environ, "JAILDOCS_TEST_MODE": "1"}
commands = [
    [sys.executable, "-m", "ruff", "check", "backend", "scripts"],
    [sys.executable, "-m", "mypy", "backend/app"],
    [sys.executable, "scripts/export_contracts.py", "--check"],
    [sys.executable, "-m", "pytest", "-q"],
]
for command in commands:
    print("Running:", " ".join(command[1:]), flush=True)
    result = subprocess.run(command, cwd=root, env=env, check=False)
    if result.returncode:
        raise SystemExit(result.returncode)
if "--skip-frontend" in sys.argv:
    print("Frontend checks skipped by request (--skip-frontend).")
else:
    frontend = root / "frontend"
    npm = shutil.which("npm")  # npm is npm.cmd on Windows; a bare "npm" is not found there
    if npm is None:
        raise SystemExit("npm not found; install Node 22 or pass --skip-frontend")
    if not (frontend / "node_modules").is_dir():
        raise SystemExit("frontend/node_modules missing: run `npm ci` or pass --skip-frontend")
    for command in ([npm, "run", "typecheck"], [npm, "run", "build"]):
        print("Running:", " ".join(command[1:]), flush=True)
        result = subprocess.run(command, cwd=frontend, env=env, check=False)
        if result.returncode:
            raise SystemExit(result.returncode)
print(
    "Stage 1 checks passed. Semantic extraction, Windows smoke, and later domain "
    "stages remain pending."
)
