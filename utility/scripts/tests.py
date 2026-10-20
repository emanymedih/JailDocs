"""One cross-platform command for all checks applicable to stage 0."""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
commands = [
    [sys.executable, "-m", "ruff", "check", "backend", "scripts"],
    [sys.executable, "-m", "mypy", "backend/app"],
    [sys.executable, "scripts/export_contracts.py", "--check"],
    [sys.executable, "-m", "pytest", "-q"],
]
for command in commands:
    print("Running:", " ".join(command[1:]), flush=True)
    result = subprocess.run(command, cwd=root, check=False)
    if result.returncode:
        raise SystemExit(result.returncode)
print("All stage 0 checks passed. Domain acceptance and Windows smoke are pending.")
